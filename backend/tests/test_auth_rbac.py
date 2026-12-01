import hashlib
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from app.db import connect, init_db, seed_if_empty, utc_timestamp

PASSWORD = "member-password"


def register(app, phone):
    session = TestClient(app)
    response = session.post("/api/auth/register", json={"phone": phone, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return session, response.json()


def patch_user(admin, user, **changes):
    response = admin.patch(f"/api/admin/users/{user['id']}", json=changes)
    assert response.status_code == 200, response.text
    return response.json()


def test_admin_seed_login_logout_and_session_expiry(app_client, admin_credentials):
    assert app_client.get("/api/health").json()["auth_enabled"] is True
    assert app_client.get("/api/auth/me").status_code == 401
    assert app_client.get("/api/decks").status_code == 401
    assert app_client.post("/api/auth/login", json=dict(admin_credentials, password="wrong-password")).status_code == 401
    assert app_client.post("/api/auth/login", json=dict(admin_credentials, password="wrong")).status_code == 401
    login = app_client.post("/api/auth/login", json=admin_credentials)
    assert login.status_code == 200
    cookie = login.headers["set-cookie"].lower()
    assert all(part in cookie for part in ("httponly", "samesite=lax", "path=/", "max-age=2592000"))
    assert "; secure" not in cookie
    user = login.json()
    assert user == app_client.get("/api/auth/me").json()
    assert (user["display_name"], user["role_id"], user["daily_ai_quota"]) == ("测试管理员", "admin", -1)
    assert user["personal_deck_id"] == f"saved-u{user['id']}"
    token = app_client.cookies["kotobit_session"]
    with connect() as conn:
        stored = conn.execute("SELECT password_hash, last_login_at FROM users WHERE id = ?", (user["id"],)).fetchone()
        algorithm, salt, digest = stored["password_hash"].split("$")
        assert algorithm == "scrypt" and len(bytes.fromhex(salt)) == 16 and bytes.fromhex(digest)
        assert stored["last_login_at"]
        assert conn.execute("SELECT token_hash FROM sessions").fetchone()[0] == hashlib.sha256(token.encode()).hexdigest()
    assert app_client.post("/api/auth/logout").status_code == 204
    app_client.cookies.set("kotobit_session", token)
    assert app_client.get("/api/auth/me").status_code == 401
    assert app_client.post("/api/auth/login", json=admin_credentials).status_code == 200
    with connect() as conn:
        conn.execute("UPDATE sessions SET expires_at = ?", (utc_timestamp(datetime.now(UTC) - timedelta(days=1)),))
    assert app_client.get("/api/auth/me").status_code == 401


def test_registration_starts_without_access(app_client):
    member, user = register(app_client.app, " +18217778517 ")
    assert (user["phone"], user["role_id"], user["permissions"], user["daily_ai_quota"]) == (
        "+18217778517", "user", [], 0,
    )
    assert member.get("/api/auth/me").json() == user
    for path in ("/api/words", "/api/review/queue", "/api/admin/users", "/api/tts/voices"):
        assert member.get(path).status_code == 403
    assert member.post("/api/ai/translate", json={"text": "Hi"}).status_code == 403
    assert member.post("/api/auth/register", json={"phone": user["phone"], "password": PASSWORD}).status_code == 409
    for phone, password in (("12345", PASSWORD), ("1 234567", PASSWORD), ("123456", "short"), ("123456", "a" * 129)):
        invalid = member.post("/api/auth/register", json={"phone": phone, "password": password})
        assert invalid.status_code == 422 and json.dumps(password) not in invalid.text


def test_role_updates_and_user_overrides_apply_to_existing_sessions(client):
    member, user = register(client.app, "18217778518")
    catalog = client.get("/api/admin/permissions").json()
    assert len(catalog) == 9 and all(set(item) == {"key", "label", "group", "description"} for item in catalog)
    role = {"id": "vip", "name": "VIP", "permissions": ["vocab.read"], "daily_ai_quota": 2}
    assert client.post("/api/admin/roles", json=role).status_code == 201
    updated = patch_user(client, user, role_id="vip")
    assert updated["effective_daily_ai_quota"] == 2 and updated["role_permissions"] == ["vocab.read"]
    assert member.get("/api/words").status_code == 200
    roles = {row["id"]: row for row in client.get("/api/admin/roles").json()}
    assert roles["vip"]["user_count"] == 1
    assert client.delete("/api/admin/roles/vip").status_code == 409
    assert client.delete("/api/admin/roles/user").status_code == 403
    patch_user(client, user, permissions_override=[], daily_ai_quota_override=0)
    assert member.get("/api/words").status_code == 403
    patch_user(client, user, permissions_override=None, daily_ai_quota_override=None)
    assert member.get("/api/words").status_code == 200 and member.get("/api/auth/me").json()["daily_ai_quota"] == 2
    assert client.patch("/api/admin/roles/vip", json={"permissions": []}).status_code == 200
    assert member.get("/api/words").status_code == 403
    patch_user(client, user, role_id="user")
    assert client.delete("/api/admin/roles/vip").status_code == 204
    admin_id = client.get("/api/auth/me").json()["id"]
    for change in ({"is_active": False}, {"role_id": "user"}):
        assert client.patch(f"/api/admin/users/{admin_id}", json=change).status_code in (400, 403)
    patch_user(client, {"id": admin_id}, permissions_override=[], daily_ai_quota_override=0)
    assert client.get("/api/auth/me").json()["daily_ai_quota"] == -1
    assert set(client.get("/api/auth/me").json()["permissions"]) == {item["key"] for item in catalog}


def test_admin_create_disable_and_password_reset(client):
    created = client.post("/api/admin/users", json={"phone": "18217778519", "password": PASSWORD})
    assert created.status_code == 201
    user = created.json()
    member = TestClient(client.app)
    login = {"phone": user["phone"], "password": PASSWORD}
    assert member.post("/api/auth/login", json=login).status_code == 200
    patch_user(client, user, password="replacement-password")
    assert member.get("/api/auth/me").status_code == 401
    assert member.post("/api/auth/login", json=login).status_code == 401
    login["password"] = "replacement-password"
    assert member.post("/api/auth/login", json=login).status_code == 200
    patch_user(client, user, is_active=False)
    assert member.get("/api/auth/me").status_code == 401
    assert member.post("/api/auth/login", json=login).status_code == 403


def test_ai_quota_day_boundary_failure_and_override(client, monkeypatch):
    from app import auth, llm

    member, user = register(client.app, "18217778520")
    second, second_user = register(client.app, "18217778521")
    for account in (user, second_user):
        patch_user(client, account, permissions_override=["ai.translate"], daily_ai_quota_override=2)

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 29, 16, 1, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(auth, "datetime", FrozenClock)
    with connect() as conn:
        conn.execute("INSERT INTO ai_usage_logs (user_id, feature, created_at) VALUES (?, 'translate', ?)",
                     (user["id"], "2026-11-29T15:59:59.000000+00:00"))
    calls = []

    async def translate(text, target, include_vocab, *, context, style):
        calls.append(text)
        if text == "failure":
            raise llm.LLMUpstreamError("mock failure")
        return llm.Translation(source_lang="en", target_lang=target, translation="你好", notes="", vocab=[])

    monkeypatch.setattr(llm, "translate_text", translate)
    assert member.post("/api/ai/translate", json={"text": "failure"}).status_code == 502
    assert member.get("/api/auth/me").json()["ai_used_today"] == 0
    for status in (200, 200, 429):
        assert member.post("/api/ai/translate", json={"text": "hello"}).status_code == status
    assert member.get("/api/auth/me").json()["ai_used_today"] == 2
    assert second.post("/api/ai/translate", json={"text": "other"}).status_code == 200
    patch_user(client, user, daily_ai_quota_override=None)
    assert member.post("/api/ai/translate", json={"text": "no quota"}).status_code == 429
    assert calls == ["failure", "hello", "hello", "other"]


def test_concurrent_ai_calls_cannot_exceed_quota(client, monkeypatch):
    from app import llm
    from starlette.concurrency import run_in_threadpool

    member, user = register(client.app, "18217778524")
    patch_user(client, user, permissions_override=["ai.translate"], daily_ai_quota_override=1)
    entered, release = Event(), Event()

    async def translate(text, target, include_vocab, *, context, style):
        assert not entered.is_set()
        entered.set()
        assert await run_in_threadpool(release.wait, 5)
        return llm.Translation(source_lang="en", target_lang=target, translation="你好", notes="", vocab=[])

    monkeypatch.setattr(llm, "translate_text", translate)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(member.post, "/api/ai/translate", json={"text": "first"})
        try:
            assert entered.wait(5)
            assert member.get("/api/auth/me").json()["ai_used_today"] == 0
            assert member.post("/api/ai/translate", json={"text": "second"}).status_code == 429
        finally:
            release.set()
        assert first.result().status_code == 200


def test_private_decks_words_search_packs_and_review_are_isolated(client):
    first, first_user = register(client.app, "18217778522")
    second, second_user = register(client.app, "18217778523")
    for account in (first_user, second_user):
        patch_user(client, account, permissions_override=["vocab.read", "vocab.write", "review.use", "packs.import", "ai.story"])
    public_deck = "en-core-starter"
    public = first.get(f"/api/words?deck_id={public_deck}&limit=1").json()["items"][0]
    assert first.post("/api/decks", json={"id": "first-notes", "name": "Private Notes"}).status_code == 201
    payload = {"lang": "en", "text": public["text"], "meaning_zh": "private meaning"}
    private = first.post("/api/words", json=dict(payload, example={
        "sentence": "Secret marmalade", "translation_zh": "秘密",
    })).json()
    assert private["id"] != public["id"] and private["deck_ids"] == [first_user["personal_deck_id"]]
    assert second.post("/api/words", json=payload).json()["id"] not in (private["id"], public["id"])
    assert first.post("/api/words", json=dict(payload, deck_id="first-notes")).json()["id"] == private["id"]
    assert first.post("/api/review/submit", json={"word_id": public["id"], "rating": 3}).status_code == 200
    assert first.get(f"/api/words/{public['id']}").json()["review_state"]["reps"] == 1
    assert second.get(f"/api/words/{public['id']}").json()["review_state"]["reps"] == 0
    assert second.get("/api/review/stats").json()["today_reviewed"] == 0
    assert first.get("/api/review/stats").json()["today_reviewed"] == 1
    assert second.get("/api/review/queue?deck_id=first-notes").json() == []
    assert second.get("/api/words?deck_id=first-notes").json()["total"] == 0
    assert second.get("/api/examples/search?q=marmalade").json() == []
    assert first.get("/api/examples/search?q=marmalade").json()[0]["word_id"] == private["id"]
    assert first_user["personal_deck_id"] not in second.get(f"/api/words/{public['id']}").json()["deck_ids"]
    assert second.get(f"/api/words/{private['id']}").status_code == 404
    for response in (
        second.delete("/api/decks/first-notes"),
        second.patch(f"/api/words/{private['id']}", json={"notes": "wrong owner"}),
        second.delete(f"/api/words/{private['id']}"),
        second.post("/api/review/submit", json={"word_id": private["id"], "rating": 3}),
        second.post("/api/ai/micro-story", json={"word_ids": [private["id"]]}),
        second.post("/api/words", json=dict(payload, deck_id="first-notes")),
        second.get("/api/packs/export/first-notes"),
    ):
        assert response.status_code == 404, response.text
    deck_ids = {deck["id"]: deck["is_public"] for deck in second.get("/api/decks").json()}
    assert deck_ids == {public_deck: True, "ja-core-starter": True, second_user["personal_deck_id"]: False}
    pack = {"schema": "kotobit-pack-v1", "deck": {"id": "first-pack", "name": "Private Pack"}, "words": [payload]}
    files = {"file": ("pack.json", json.dumps(pack).encode())}
    assert first.post("/api/packs/import", files=files).status_code == 200
    assert second.post("/api/packs/import", files=files).status_code == 409
    assert second.get("/api/packs/export/first-pack").status_code == 404
    assert first.get("/api/packs/export/first-pack").json()["words"][0]["meaning_zh"] == "private meaning"
    assert second.get(f"/api/packs/export/{public_deck}").status_code == 200


@pytest.mark.parametrize(("kind", "path"), [("audio", "clip.mp3"), ("video", "clip.mp4")])
def test_private_zip_media_requires_its_owner(client, kind, path):
    owner, user = register(client.app, "18217778525")
    patch_user(client, user, permissions_override=["vocab.read", "packs.import"])
    pack = {"schema": "kotobit-pack-v1", "deck": {"id": "private-clip", "name": "Private Clip"}, "words": [
        {"lang": "en", "text": "outtake", "meaning_zh": "片段", "examples": [
            {"sentence": "Private outtake", "translation_zh": "私有片段", "media": {kind: path}},
        ]},
    ]}
    archive_content = io.BytesIO()
    with ZipFile(archive_content, "w") as archive:
        archive.writestr("pack.json", json.dumps(pack))
        archive.writestr(path, b"private media")
    uploaded = owner.post("/api/packs/import", files={"file": ("pack.zip", archive_content.getvalue())})
    assert uploaded.status_code == 200, uploaded.text
    url = owner.get("/api/examples/search?q=Private+outtake").json()[0][f"{kind}_url"]
    assert client.get(url).status_code == 404
    assert client.get(url.replace("/private-clips/", "/PRIVATE-CLIPS/")).status_code == 404
    assert TestClient(client.app).get(url).status_code == 404
    response = owner.get(url)
    assert response.content == b"private media" and response.headers["cache-control"] == "private, no-store"


def test_v1_migration_preserves_catalog_fts_and_review_history(settings):
    from contextlib import closing

    now = "2020-01-02T00:00:00.000000+00:00"
    with closing(sqlite3.connect(settings.db_path)) as legacy, legacy:
        legacy.executescript(f"""
            PRAGMA foreign_keys = ON;
            CREATE TABLE decks (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '',
                lang TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'basic', cover_image TEXT DEFAULT '',
                meta_json TEXT DEFAULT '{{}}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE words (id INTEGER PRIMARY KEY AUTOINCREMENT, lang TEXT NOT NULL, text TEXT NOT NULL,
                reading TEXT DEFAULT '', pitch_or_pos TEXT DEFAULT '', meaning_zh TEXT NOT NULL,
                meaning_en TEXT DEFAULT '', register_tag TEXT DEFAULT '', notes TEXT DEFAULT '',
                tags_json TEXT DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(lang, text));
            CREATE TABLE deck_words (deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
                sort_order INTEGER DEFAULT 0, PRIMARY KEY (deck_id, word_id));
            CREATE TABLE examples (id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE, lang TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'real_life', sentence TEXT NOT NULL,
                reading_sentence TEXT DEFAULT '', translation_zh TEXT NOT NULL, source_title TEXT DEFAULT '',
                source_meta_json TEXT DEFAULT '{{}}', media_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
                external_key TEXT DEFAULT '', created_at TEXT NOT NULL);
            CREATE TABLE media_assets (id TEXT PRIMARY KEY);
            CREATE VIRTUAL TABLE examples_fts USING fts5(sentence, translation_zh, source_title,
                content='examples', content_rowid='id', tokenize='trigram');
            CREATE TRIGGER examples_ai AFTER INSERT ON examples BEGIN
                INSERT INTO examples_fts(rowid, sentence, translation_zh, source_title)
                VALUES (new.id, new.sentence, new.translation_zh, new.source_title);
            END;
            CREATE TABLE review_states (word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
                state INTEGER DEFAULT 0, stability REAL DEFAULT 0, difficulty REAL DEFAULT 0, reps INTEGER DEFAULT 0,
                lapses INTEGER DEFAULT 0, last_review_at TEXT, due_at TEXT NOT NULL);
            CREATE TRIGGER words_ai AFTER INSERT ON words BEGIN
                INSERT INTO review_states (word_id, due_at) VALUES (new.id, new.created_at);
            END;
            CREATE TABLE review_logs (id INTEGER PRIMARY KEY, word_id INTEGER REFERENCES words(id) ON DELETE CASCADE,
                rating INTEGER NOT NULL, reviewed_at TEXT NOT NULL);
            INSERT INTO decks (id, name, lang, created_at, updated_at) VALUES ('legacy', 'Legacy', 'en', '{now}', '{now}');
            INSERT INTO decks (id, name, lang, created_at, updated_at)
                VALUES ('saved-u1', 'Legacy Custom Deck', 'en', '{now}', '{now}');
            INSERT INTO words (id, lang, text, meaning_zh, created_at, updated_at) VALUES
                (41, 'en', 'legacy', '遗产', '{now}', '{now}'), (99, 'en', 'deleted', '已删', '{now}', '{now}');
            DELETE FROM words WHERE id = 99;
            INSERT INTO deck_words VALUES ('legacy', 41, 7);
            INSERT INTO examples (id, word_id, lang, sentence, translation_zh, created_at)
                VALUES (32, 41, 'en', 'Legacy marmalade', '遗产', '{now}');
            UPDATE review_states SET state = 2, reps = 3, stability = 12, last_review_at = '{now}' WHERE word_id = 41;
            INSERT INTO review_logs VALUES (22, 41, 3, '{now}');
        """)
    for _ in range(2):
        init_db()
        seed_if_empty()
    with connect() as conn:
        admin_id = conn.execute("SELECT id FROM users WHERE role_id = 'admin'").fetchone()[0]
        assert conn.execute("SELECT owner_user_id FROM decks WHERE id = ?", (f"saved-u{admin_id}",)).fetchone()[0] == admin_id
        assert conn.execute("SELECT name FROM decks WHERE id = 'saved-u1'").fetchone()[0] == "Legacy Custom Deck"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT * FROM deck_words WHERE deck_id = 'legacy'").fetchone()[:] == ("legacy", 41, 7)
        assert conn.execute("SELECT owner_user_id FROM words WHERE id = 41").fetchone()[0] is None
        assert conn.execute("SELECT reps, stability FROM user_review_states WHERE user_id = ? AND word_id = 41",
                            (admin_id,)).fetchone()[:] == (3, 12)
        assert [tuple(row) for row in conn.execute("SELECT user_id, word_id, rating FROM user_review_logs")] == [(admin_id, 41, 3)]
        assert conn.execute("SELECT rowid FROM examples_fts WHERE examples_fts MATCH 'marmalade'").fetchone()[0] == 32
        conn.execute("UPDATE examples SET sentence = 'Updated citrus' WHERE id = 32")
        assert conn.execute("SELECT rowid FROM examples_fts WHERE examples_fts MATCH 'citrus'").fetchone()[0] == 32
        word_id = conn.execute("""INSERT INTO words (lang, text, meaning_zh, created_at, updated_at, owner_user_id)
                               VALUES ('en', 'legacy', '我的', ?, ?, ?) RETURNING id""", (now, now, admin_id)).fetchone()[0]
        assert word_id > 99
        assert conn.execute("SELECT count(*) FROM user_review_states").fetchone()[0] == 1
