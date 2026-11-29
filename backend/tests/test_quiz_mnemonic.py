import json

import httpx
import pytest
from pydantic import SecretStr

from app.db import AUTH_SCHEMA, SCHEMA, connect, init_db, utc_timestamp
from test_auth_rbac import patch_user, register
from test_core import add_word

QUIZ = "/api/review/quiz"
MNEMONIC = "/api/ai/mnemonic"
CARD = {
    "hook": "把被剪掉的镜头想成从盒子里拿出来的花絮。",
    "breakdown": "out（出去）加 take（一次拍摄）。",
    "confusable": [{"word": "take", "diff": "take 是一次拍摄，不一定被剪掉。"}],
    "tip": "在电影片尾找 outtakes，常能看到笑场片段。",
}


@pytest.fixture
def mnemonic_gateway(settings, monkeypatch):
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr("test-key"))
    monkeypatch.setattr(settings, "LLM_TEXT_MODEL", "mnemonic-test-model")
    original_client = httpx.AsyncClient

    def setup(result):
        calls = []

        def handle(request):
            calls.append(json.loads(request.content))
            content = f"```json\n{json.dumps(result, ensure_ascii=False)}\n```"
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(
            transport=httpx.MockTransport(handle), **kwargs,
        ))
        return calls

    return setup


def _public_words(client, lang="en"):
    return client.get("/api/words", params={"lang": lang, "limit": 100}).json()["items"]


def test_quiz_uses_due_queue_and_returns_distinct_distractors(client):
    params = {"lang": "ja", "deck_id": "ja-core-starter", "limit": 2}
    first = client.get("/api/review/queue", params=params).json()[0]
    assert client.post("/api/review/submit", json={"word_id": first["id"], "rating": 4}).status_code == 200
    queue = client.get("/api/review/queue", params=params).json()
    response = client.get(QUIZ, params=params)
    assert response.status_code == 200, response.text
    visible = {word["id"]: word for word in _public_words(client, "ja")}
    cards = response.json()
    assert [card["id"] for card in cards] == [card["id"] for card in queue]
    assert first["id"] not in {card["id"] for card in cards}
    for card, queued in zip(cards, queue, strict=True):
        assert card["interval_previews"] == queued["interval_previews"]
        distractors = card["distractors"]
        assert len(distractors) == len({item["word_id"] for item in distractors}) == 3
        for item in distractors:
            word = visible[item["word_id"]]
            assert word["lang"] == card["lang"] == "ja"
            assert item == {"word_id": word["id"], **{key: word[key] for key in ("text", "reading", "meaning_zh")}}
            assert item["word_id"] != card["id"]
            assert item["text"].lower() != card["text"].lower()
            assert item["meaning_zh"] != card["meaning_zh"]


def test_quiz_custom_drill_preserves_order_and_only_uses_visible_words(client):
    owner, user = register(client.app, "+18217778517")
    other, other_user = register(client.app, "+18217778518")
    assert owner.get(QUIZ).status_code == 403
    for member in (user, other_user):
        patch_user(client, member, permissions_override=["review.use", "vocab.write"])
    word = add_word(owner, "turntable", meaning_zh="唱盘")
    preferred = add_word(owner, "stylus", reading="/ˈstaɪləs/", meaning_zh="唱针")
    public = _public_words(client)[0]
    excluded = [
        add_word(other, "record player", meaning_zh="留声机"),
        add_word(owner, "TURNTABLE", meaning_zh="旋转台"),
        add_word(owner, "platter", meaning_zh=word["meaning_zh"]),
        add_word(owner, "針", lang="ja", meaning_zh="针"),
    ]
    response = owner.get(QUIZ, params={"deck_id": user["personal_deck_id"], "limit": 1,
                                       "word_ids": f"{word['id']},{excluded[0]['id']},{public['id']}"})
    assert response.status_code == 200, response.text
    cards = response.json()
    assert [card["id"] for card in cards] == [word["id"], public["id"]]
    distractors = cards[0]["distractors"]
    assert distractors[0]["word_id"] == preferred["id"]
    assert len(distractors) == 3
    assert {item["word_id"] for item in distractors[1:]} <= {item["id"] for item in _public_words(client)}
    assert set(cards[0]["interval_previews"]) == {"1", "2", "3", "4"}
    assert other.get(QUIZ, params={"word_ids": str(word["id"])}).json() == []


def test_quiz_batches_deck_and_fallback_sampling_for_mixed_cards(client, monkeypatch):
    from app import db

    preferred = [add_word(client, f"deck-quiz-{index}", meaning_zh=f"不同词义{index}") for index in range(4)]
    japanese = _public_words(client, "ja")[0]
    original_connect = db.sqlite3.connect
    statements = []

    def traced_connect(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(db.sqlite3, "connect", traced_connect)
    response = client.get(QUIZ, params={
        "deck_id": preferred[0]["deck_ids"][0],
        "word_ids": ",".join(str(word["id"]) for word in [*preferred, japanese, preferred[0]]),
    })
    assert response.status_code == 200, response.text
    cards = response.json()
    preferred_ids = {word["id"] for word in preferred}
    for card in [*cards[:4], cards[5]]:
        assert {item["word_id"] for item in card["distractors"]} == preferred_ids - {card["id"]}
    assert len({item["word_id"] for item in cards[4]["distractors"]}) == 3
    assert not preferred_ids.intersection(item["word_id"] for item in cards[4]["distractors"])
    candidate_queries = [sql for sql in statements if "w.id AS word_id, w.text" in sql]
    assert len(candidate_queries) == 2
    assert all("ORDER BY random()" not in sql for sql in candidate_queries)


@pytest.mark.parametrize("word_ids", ["", "1,", "0", "-1", "1.5", "9223372036854775808", ",".join(["1"] * 31)])
def test_quiz_rejects_invalid_custom_ids(client, word_ids):
    assert client.get(QUIZ, params={"word_ids": word_ids}).status_code == 422


def test_mnemonic_persists_and_cache_needs_no_quota(client, mnemonic_gateway):
    reader, user = register(client.app, "+18217778517")
    patch_user(client, user, permissions_override=["vocab.read"], daily_ai_quota_override=0)
    word, uncached, *_ = _public_words(client)
    word_id = word["id"]
    assert word["mnemonic"] is None
    calls = mnemonic_gateway(dict(CARD, hook=f" {CARD['hook']} ", confusable=[None, {"word": "take"}, *CARD["confusable"]]))
    response = client.post(MNEMONIC, json={"word_id": word_id})
    assert response.status_code == 200, response.text
    assert response.json() == {"word_id": word_id, "cached": False, "mnemonic": CARD}
    assert len(calls) == 1
    assert (calls[0]["model"], calls[0]["max_tokens"]) == ("mnemonic-test-model", 4096)
    assert json.loads(calls[0]["messages"][1]["content"])["text"] == word["text"]
    assert client.get(f"/api/words/{word_id}").json()["mnemonic"] == CARD

    calls.clear()
    cached = reader.post(MNEMONIC, json={"word_id": word_id})
    assert cached.status_code == 200, cached.text
    assert cached.json() == {"word_id": word_id, "cached": True, "mnemonic": CARD}
    assert reader.post(MNEMONIC, json={"word_id": uncached["id"]}).status_code == 429
    assert calls == []
    with connect() as conn:
        assert json.loads(conn.execute("SELECT mnemonic_json FROM words WHERE id = ?", (word_id,)).fetchone()[0]) == CARD
        usage = conn.execute("SELECT user_id, feature, pending FROM ai_usage_logs").fetchall()
        assert [(row["feature"], row["pending"]) for row in usage] == [("mnemonic", 0)]
        assert usage[0]["user_id"] != user["id"]


def test_mnemonic_requires_visibility_and_admin_for_public_force(client, mnemonic_gateway):
    owner, user = register(client.app, "+18217778517")
    public = _public_words(client)[0]
    assert owner.post(MNEMONIC, json={"word_id": public["id"]}).status_code == 403
    patch_user(client, user, permissions_override=["vocab.read", "vocab.write"], daily_ai_quota_override=1)
    private = add_word(owner)
    calls = mnemonic_gateway(CARD)
    assert client.post(MNEMONIC, json={"word_id": private["id"]}).status_code == 404
    assert owner.post(MNEMONIC, json={"word_id": public["id"], "force": True}).status_code == 403
    assert calls == []
    assert owner.post(MNEMONIC, json={"word_id": private["id"], "force": True}).json()["cached"] is False
    assert owner.post(MNEMONIC, json={"word_id": private["id"], "force": True}).status_code == 429
    assert client.post(MNEMONIC, json={"word_id": public["id"], "force": True}).json()["cached"] is False
    assert len(calls) == 2


def test_mnemonic_migrates_existing_words_idempotently(settings):
    legacy_schema = SCHEMA.replace(",\n    mnemonic_json TEXT NOT NULL DEFAULT ''", "")
    now = utc_timestamp()
    with connect() as conn:
        conn.executescript(AUTH_SCHEMA + legacy_schema)
        assert "mnemonic_json" not in {row["name"] for row in conn.execute("PRAGMA table_info(words)")}
        word_id = conn.execute("INSERT INTO words (lang, text, meaning_zh, created_at, updated_at) "
                               "VALUES ('en', 'outtake', '花絮', ?, ?) RETURNING id", (now, now)).fetchone()[0]
    init_db()
    with connect() as conn:
        row = conn.execute("SELECT text, mnemonic_json FROM words WHERE id = ?", (word_id,)).fetchone()
        assert tuple(row) == ("outtake", "")
        conn.execute("UPDATE words SET mnemonic_json = ? WHERE id = ?", (json.dumps(CARD), word_id))
    init_db()
    with connect() as conn:
        assert json.loads(conn.execute("SELECT mnemonic_json FROM words WHERE id = ?", (word_id,)).fetchone()[0]) == CARD
