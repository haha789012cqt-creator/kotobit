import asyncio
import json
import re
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


def add_word(client, text="outtake", **fields):
    data = {"lang": "en", "text": text, "meaning_zh": "花絮", **fields}
    response = client.post("/api/words", json=data)
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_config_and_health(client, settings):
    assert client.get("/api/health").json() == {
        "status": "ok", "version": "0.1.0", "db_words": 48,
        "db_decks": 2, "llm_configured": False, "auth_enabled": True,
    }
    assert settings.db_path == settings.DATA_DIR / "kotobit.db"
    assert (settings.media_dir / "tts").is_dir()
    assert (settings.media_dir / "clips").is_dir()
    assert client.post("/api/ai/translate", json={"text": "hello"}).status_code == 503
    assert client.post("/api/packs/import").status_code == 422


def test_dotenv_cwd_overrides_project_file(tmp_path, monkeypatch):
    from app.config import Settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TTS_VOICE_JA", raising=False)
    (tmp_path / ".env").write_text("TTS_VOICE_JA=ja-JP-KeitaNeural\nUNRELATED=ok\n")
    assert Settings().TTS_VOICE_JA == "ja-JP-KeitaNeural"


def test_seed_and_connection(settings):
    from app.db import connect, init_db, seed_if_empty

    init_db()
    seed_if_empty()
    with connect() as conn:
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        admin_id = conn.execute("SELECT id FROM users WHERE role_id = 'admin'").fetchone()[0]
        personal_deck = f"saved-u{admin_id}"
        conn.execute("DELETE FROM decks WHERE id = ?", (personal_deck,))
    init_db()
    seed_if_empty()
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM words").fetchone()[0] == 48
        assert conn.execute("SELECT name, owner_user_id FROM decks WHERE id = ?", (personal_deck,)).fetchone()[:] == (
            "我的生词本", admin_id,
        )
        assert not conn.execute("SELECT 1 FROM decks WHERE id = 'custom-saved'").fetchone()
        for lang in ("en", "ja"):
            rows = conn.execute(
                "SELECT w.reading, w.pitch_or_pos, w.register_tag, count(e.id) AS n "
                "FROM words w JOIN examples e ON e.word_id = w.id WHERE w.lang = ? GROUP BY w.id",
                (lang,),
            ).fetchall()
            assert len(rows) == 24
            assert all(row['reading'] and row['pitch_or_pos'] and row['register_tag'] and 2 <= row['n'] <= 3 for row in rows)
            if lang == "ja":
                assert all(re.fullmatch(r"[ぁ-ゖー]+", row['reading']) for row in rows)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_media_migration_keeps_existing_sound_and_image_paths(settings):
    from app.db import connect, init_db

    settings.media_dir
    with connect() as conn:
        conn.execute("""CREATE TABLE media_assets (id TEXT PRIMARY KEY, audio_path TEXT, image_path TEXT,
                     duration_ms INTEGER, mime_audio TEXT, created_at TEXT NOT NULL)""")
        conn.execute("INSERT INTO media_assets VALUES ('old', 'a.mp3', 'i.png', 900, 'audio/mpeg', '2020-01-01')")
    for _ in range(2):
        init_db()
    with connect() as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = 'old'").fetchone()
        assert "video_path" in row.keys()
        assert (row["audio_path"], row["image_path"], row["video_path"]) == ("a.mp3", "i.png", "")


def test_pack_reimport_and_fts_triggers(settings):
    from app.db import connect, init_db
    from app.packs import import_pack_dict

    init_db()
    pack = {
        "schema": "kotobit-pack-v1",
        "deck": {"id": "demo", "name": "Demo", "lang": "en"},
        "words": [{"lang": "en", "text": "rain", "meaning_zh": "雨", "examples": [
            {"external_key": "clip1", "sentence": "Marmalade rain", "translation_zh": "下雨啦",
             "media": {"audio": "media/a.mp3", "duration_ms": 1200}},
            {"sentence": "Keyless rain", "translation_zh": "又下雨"},
        ]}],
    }
    with connect() as conn:
        stats = import_pack_dict(conn, pack, lambda path: "clips/" + Path(path).name)
        assert stats == {"deck_id": "demo", "words_upserted": 1, "examples_upserted": 2, "media_saved": 1}
        assert conn.execute("SELECT audio_path, duration_ms FROM media_assets").fetchone()[:] == ("clips/a.mp3", 1200)
        before = [row[0] for row in conn.execute("SELECT id FROM examples ORDER BY id")]

        def found(term):
            return [row[0] for row in conn.execute(
                "SELECT rowid FROM examples_fts WHERE examples_fts MATCH ?", (term,),
            )]

        assert found("marmalade") == before[:1]
        pack['words'][0]['examples'][0]['sentence'] = "Watermelon rain"
        import_pack_dict(conn, pack)
        assert [row[0] for row in conn.execute("SELECT id FROM examples ORDER BY id")] == before
        assert conn.execute("SELECT count(media_id) FROM examples").fetchone()[0] == 1
        assert not found("marmalade")
        assert found("watermelon") == before[:1]
        assert found("keyless") == before[1:]
        conn.execute("DELETE FROM examples WHERE id = ?", (before[0],))
        assert not found("watermelon")
        conn.execute("DELETE FROM words")
        assert not found("keyless")


def test_word_search_uses_trigram_for_long_queries_and_substring_for_short(client, monkeypatch):
    from app import db

    en = add_word(client, 'Stargazer "Nebula"', meaning_en="astronomical phrase", meaning_zh="星际观测者")
    ja = add_word(client, "金木犀の香り", lang="ja", reading="きんもくせい", meaning_zh="秋天的桂花香")
    original_connect = db.sqlite3.connect
    statements = []

    def traced_connect(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(db.sqlite3, "connect", traced_connect)
    for word, term in [(en, "z"), (en, "rg"), (en, " GAZ "), (en, '"Nebula"'), (en, "tronom"),
                       (en, "际观"), (en, "际观测"), (ja, "犀"), (ja, "木犀"), (ja, "木犀の"), (ja, "もくせ")]:
        statements.clear()
        response = client.get("/api/words", params={"q": term, "deck_id": word["deck_ids"][0]})
        assert response.status_code == 200, response.text
        assert [item["id"] for item in response.json()["items"]] == [word["id"]]
        assert any("words_fts MATCH" in sql for sql in statements) == (len(term.strip()) >= 3)

    assert client.patch(f"/api/words/{en['id']}", json={"text": "Orbiting"}).status_code == 200
    assert client.get("/api/words", params={"q": "gazer"}).json()["total"] == 0
    assert client.get("/api/words", params={"q": "rbiting"}).json()["total"] == 1
    assert client.delete(f"/api/words/{en['id']}").status_code == 204
    assert client.get("/api/words", params={"q": "rbiting"}).json()["total"] == 0


def test_word_fts_backfills_legacy_catalog_and_repairs_row_count(settings):
    from app.db import AUTH_SCHEMA, OWNER_COLUMN, SCHEMA, connect, init_db, utc_timestamp

    with connect() as conn:
        conn.executescript(AUTH_SCHEMA + SCHEMA.replace(f",\n    {OWNER_COLUMN}", ""))
        conn.executescript("CREATE TRIGGER words_ai AFTER INSERT ON words BEGIN SELECT 1; END;")
        now = utc_timestamp()
        word_id = conn.execute("INSERT INTO words (lang, text, meaning_zh, created_at, updated_at) "
                               "VALUES ('ja', '金木犀', '桂花', ?, ?)", (now, now)).lastrowid
        assert conn.execute("SELECT 1 FROM pragma_table_info('words') WHERE name = 'owner_user_id'").fetchone() is None
    init_db()
    with connect() as conn:
        assert conn.execute("SELECT rowid FROM words_fts WHERE words_fts MATCH '金木犀'").fetchone()[0] == word_id
        conn.execute("INSERT INTO words_fts(words_fts) VALUES('delete-all')")
    init_db()
    init_db()
    with connect() as conn:
        assert conn.execute("SELECT rowid FROM words_fts WHERE words_fts MATCH '金木犀'").fetchone()[0] == word_id
        assert conn.execute("SELECT count(*) FROM words_fts_docsize").fetchone()[0] == 1
        assert [row[0] for row in conn.execute("SELECT name FROM pragma_index_info('words_by_lang_owner')")] == [
            "lang", "owner_user_id", "id",
        ]
        assert [row[0] for row in conn.execute("SELECT name FROM pragma_index_info('deck_words_by_deck_order')")] == [
            "deck_id", "sort_order", "word_id",
        ]


def test_bulk_import_cli_imports_multiple_public_packs(settings, tmp_path):
    from app.db import connect

    paths = []
    for deck_id, term in [("sky-pack", "moonbeam"), ("sea-pack", "seashell")]:
        path = tmp_path / f"{deck_id}.json"
        path.write_text(json.dumps({
            "schema": "kotobit-pack-v1", "deck": {"id": deck_id, "name": deck_id, "lang": "en"},
            "words": [{"lang": "en", "text": term, "meaning_zh": "词义", "examples": [
                {"sentence": f"Look at the {term}.", "translation_zh": "看那边。"},
            ]}],
        }), encoding="utf-8")
        paths.append(str(path))
    result = subprocess.run([sys.executable, "-m", "app.bulk_import", *paths],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert "sky-pack: 1 words, 1 examples" in result.stdout
    assert "sea-pack: 1 words, 1 examples" in result.stdout
    assert re.search(r"Total: 2 packs in \d+\.\d+s", result.stdout)
    with connect() as conn:
        rows = conn.execute("SELECT d.id, d.owner_user_id, w.text, w.owner_user_id, e.sentence FROM decks d "
                            "JOIN deck_words dw ON d.id = dw.deck_id JOIN words w ON dw.word_id = w.id "
                            "JOIN examples e ON e.word_id = w.id ORDER BY d.id")
        assert [tuple(row) for row in rows] == [
            ("sea-pack", None, "seashell", None, "Look at the seashell."),
            ("sky-pack", None, "moonbeam", None, "Look at the moonbeam."),
        ]


def test_decks_and_words_crud(client):
    deck = {"id": "tv-night", "name": "TV Night", "lang": "mixed"}
    assert client.post("/api/decks", json=deck).status_code == 201
    assert client.post("/api/decks", json=deck).status_code == 409
    assert client.delete("/api/decks/en-core-starter").status_code == 403
    personal_deck = client.get("/api/auth/me").json()["personal_deck_id"]
    assert client.delete(f"/api/decks/{personal_deck}").status_code == 403
    example = {"sentence": "The credits hide a rooftop outtake.", "translation_zh": "片尾藏着一段楼顶花絮。", "source_type": "drama"}
    word = add_word(client, deck_id="tv-night", tags=["film"], example=example)
    word_id = word['id']
    assert add_word(client, deck_id="tv-night", example=example)['id'] == word_id
    filtered = client.get("/api/words", params={
        "deck_id": "tv-night", "lang": "en", "source_type": "drama", "q": "OUTTAKE", "limit": 1, "offset": 0,
    }).json()
    assert filtered['total'] == len(filtered['items']) == 1
    assert filtered['items'][0]['review_state']['state'] == 0
    assert next(deck for deck in client.get("/api/decks").json() if deck['id'] == "tv-night")['word_count'] == 1
    detail = client.get(f"/api/words/{word_id}").json()
    assert detail['tags'] == ["film"] and len(detail['examples']) == 1
    assert client.patch(f"/api/words/{word_id}", json={"notes": "Cut in editing"}).json()['notes'] == "Cut in editing"
    assert client.patch(f"/api/words/{word_id}", json={"meaning_zh": None}).status_code == 422
    assert client.post(f"/api/words/{word_id}/examples", json={"sentence": "Play the outtake.", "translation_zh": "放一下花絮。"}).status_code == 201
    search = client.get("/api/examples/search", params={"q": "楼顶花絮", "lang": "en", "source_type": "drama"})
    assert [hit['word_id'] for hit in search.json()] == [word_id]
    assert client.get("/api/examples/search", params={"q": "楼顶"}).json()
    assert client.get("/api/examples/search", params={"q": '" OR *'}).status_code == 200
    assert client.delete("/api/decks/tv-night").status_code == 204
    assert client.get(f"/api/words/{word_id}").status_code == 200
    assert client.delete(f"/api/words/{word_id}").status_code == 204
    assert client.get(f"/api/words/{word_id}").status_code == 404
    assert client.get("/api/examples/search", params={"q": "rooftop"}).json() == []
    assert client.post("/api/words", json={"lang": "en", "text": "x", "meaning_zh": "未知", "deck_id": "missing"}).status_code == 404
    assert client.get(f"/api/words/{2**63}").status_code == 422


def test_pack_rolls_back_when_media_extraction_fails(settings):
    from app.db import connect, init_db
    from app.packs import import_pack_dict

    init_db()
    pack = {
        "schema": "kotobit-pack-v1",
        "deck": {"id": "failed", "name": "Failed", "lang": "en"},
        "words": [{"lang": "en", "text": "rain", "meaning_zh": "雨", "examples": [
            {"sentence": "Rain fell.", "translation_zh": "下雨了。"},
            {"sentence": "It poured.", "translation_zh": "下起了大雨。", "media": {"audio": "../outside.mp3"}},
        ]}],
    }
    with connect() as conn:
        with pytest.raises(ValueError, match="relative media path"):
            import_pack_dict(conn, pack, lambda path: pytest.fail(f"Unexpected extraction: {path}"))
        for table in ("decks", "words", "examples", "user_review_states"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        assert conn.execute("SELECT rowid FROM examples_fts WHERE examples_fts MATCH 'rain'").fetchall() == []


def test_fsrs_5_vectors_and_transitions():
    from app.fsrs import preview_intervals, schedule_review

    now = datetime(2026, 1, 5, tzinfo=UTC)
    assert preview_intervals({}, now) == {1: "10m", 2: "15m", 3: "3d", 4: "16d"}
    first = schedule_review({}, 3, now)
    assert first['stability'] == pytest.approx(3.173)
    assert first['difficulty'] == pytest.approx(5.282434, abs=1e-6)
    review_at = now + timedelta(days=3)
    recalled = schedule_review(first, 3, review_at)
    assert recalled['stability'] == pytest.approx(10.738926, abs=1e-6)
    assert recalled['interval_days'] == 11 and recalled['reps'] == 2
    lapse = schedule_review(first, 1, review_at)
    assert lapse['state'] == 3 and lapse['lapses'] == 1
    assert lapse['due_at'] == (review_at + timedelta(minutes=10)).isoformat(timespec="microseconds")
    assert schedule_review(lapse, 3, review_at + timedelta(minutes=10))['state'] == 2
    learning = schedule_review({}, 1, now)
    assert learning['state'] == 1 and learning['lapses'] == 0
    same_day = schedule_review(learning, 3, now + timedelta(minutes=10))
    assert same_day['stability'] == pytest.approx(0.566698, abs=1e-6)
    with pytest.raises(ValueError):
        schedule_review({}, 5, now)


def test_review_queue_submit_stats(client, settings):
    from app.db import connect

    first = add_word(client, example={"sentence": "Watch the outtake.", "translation_zh": "看花絮。"})
    next_word = add_word(client, "rough cut")
    personal_deck = client.get("/api/auth/me").json()["personal_deck_id"]
    url = f"/api/review/queue?deck_id={personal_deck}&lang=en"
    initial = client.get(url).json()
    assert initial[0]['examples'] and initial[0]['interval_previews']['1'] == "10m"
    assert client.post("/api/review/submit", json={"word_id": first['id'], "rating": 5}).status_code == 422
    reviewed = client.post("/api/review/submit", json={"word_id": next_word['id'], "rating": 3}).json()
    assert reviewed['state'] == 2 and reviewed['interval_days'] == 3 and reviewed['interval_previews']
    assert [card['id'] for card in client.get(url).json()] == [first['id']]
    with connect() as conn:
        conn.execute("UPDATE user_review_states SET due_at = '2020-01-01' WHERE word_id = ?", (next_word['id'],))
    assert [card['id'] for card in client.get(url).json()] == [next_word['id'], first['id']]
    assert client.get("/api/review/stats").json() == {
        "today_reviewed": 1, "due_count": 1, "mastered_count": 0, "streak": 1,
    }


def test_english_nlp(client):
    tokens = client.post("/api/nlp/analyze", json={"text": "Don't  overthink well-known words!", "lang": "en"}).json()['tokens']
    assert "".join(token['surface'] for token in tokens) == "Don't  overthink well-known words!"
    assert [token['surface'] for token in tokens if token['is_word']] == ["Don't", "overthink", "well-known", "words"]


def test_japanese_furigana(client):
    pytest.importorskip("fugashi")
    pytest.importorskip("unidic_lite")
    tokens = client.post("/api/nlp/analyze", json={"text": "猫が 走った。", "lang": "ja"}).json()['tokens']
    assert "".join(token['surface'] for token in tokens) == "猫が 走った。"
    assert tokens[0]['has_kanji'] and tokens[0]['reading'] == "ねこ"
    assert any(token['lemma'] == "走る" and token['reading'] == "はしっ" for token in tokens)
    assert tokens[1]['pos'] == "助詞" and not tokens[-1]['is_word']


def test_japanese_dictionary_fallback(monkeypatch):
    from app import nlp

    monkeypatch.setattr(nlp, "_get_tagger", lambda: None)
    tokens = nlp.analyze_text("カナ 猫。", "ja")
    assert [(token['surface'], token['reading'], token['has_kanji']) for token in tokens] == [
        ("カナ", "かな", False), (" ", "", False), ("猫", "", True), ("。", "", False),
    ]


def test_japanese_dictionary_feature_mapping(client, monkeypatch):
    from app import nlp

    nodes = [
        SimpleNamespace(surface="猫", feature=SimpleNamespace(kana="ネコ", lemma="猫", pos1="名詞")),
        SimpleNamespace(surface="は", feature=SimpleNamespace(kana="ハ", pron="ワ", lemma="は", pos1="助詞")),
        SimpleNamespace(surface="走る", feature=SimpleNamespace(pron="ハシル", lemma="走る", pos1="動詞")),
        SimpleNamespace(surface="。", feature=SimpleNamespace(lemma="。", pos1="補助記号")),
    ]
    monkeypatch.setattr(nlp, "_get_tagger", lambda: lambda text: nodes)
    tokens = client.post("/api/nlp/analyze", json={"text": "猫は 走る。", "lang": "ja"}).json()['tokens']
    assert [(token['surface'], token['reading'], token['is_word']) for token in tokens] == [
        ("猫", "ねこ", True), ("は", "は", True), (" ", "", False), ("走る", "はしる", True), ("。", "", False),
    ]


def test_tts_concurrent_retry_and_static_cache(client, settings, monkeypatch):
    from app import tts

    attempts = []

    async def save(text, voice, path):
        attempts.append(path)
        path.write_bytes(b"partial")
        await asyncio.sleep(0)
        if len(attempts) == 1:
            raise tts.TransientSpeechError("upstream reset")
        path.write_bytes(b"ID3 mocked audio")

    monkeypatch.setattr(tts, "_save_audio", save)

    async def play_twice():
        return await asyncio.gather(*(tts.synthesize_speech("Hello", "en") for _ in range(2)))

    first, second = asyncio.run(play_twice())
    assert first['audio_url'] == second['audio_url'] and not first['cached'] and second['cached']
    assert len(attempts) == 2 and not any(path.exists() for path in attempts)
    assert re.fullmatch(r"/media/tts/[0-9a-f]{2}/[0-9a-f]{40}\.mp3", first['audio_url'])
    served = client.get(first['audio_url'])
    assert served.content == b"ID3 mocked audio" and "max-age=" in served.headers['cache-control']
    assert client.post("/api/tts", json={"text": "Hello", "lang": "en"}).json() == second
    assert client.post("/api/tts", json={"text": "Hello", "lang": "en", "voice": "en-US-GuyNeural"}).json()['audio_url'] != first['audio_url']
    assert "ja-JP-KeitaNeural" in client.get("/api/tts/voices").json()['ja']


def test_tts_failure_never_publishes_partial_file(client, settings, monkeypatch):
    from app import tts

    async def save(text, voice, path):
        path.write_bytes(b"partial")
        raise tts.SpeechError("upstream rejected request")

    monkeypatch.setattr(tts, "_save_audio", save)
    assert client.post("/api/tts", json={"text": "broken", "lang": "en"}).status_code == 502
    assert not list(settings.media_dir.rglob("*.mp3"))
    assert not list(settings.media_dir.rglob("*.tmp"))


def test_spa_fallback_never_catches_api_or_media(settings, tmp_path):
    from app.main import create_app

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>Kotobit</html>")
    (dist / "app.js").write_text("export {}")
    with TestClient(create_app(frontend_dir=dist)) as client:
        assert client.get("/review/today").text == "<html>Kotobit</html>"
        assert client.get("/app.js").text == "export {}"
        for missing in ("/api/missing", "/media/missing", "/missing.js", "/assets/missing"):
            assert client.get(missing).status_code == 404
        assert client.post("/api/not-implemented").status_code == 404
