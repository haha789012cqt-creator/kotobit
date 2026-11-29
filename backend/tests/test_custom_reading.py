import json
import sqlite3

import httpx
import pytest
from pydantic import SecretStr

from app.auth import seed_auth
from app.db import AUTH_SCHEMA, SCHEMA, connect, init_db, utc_timestamp
from test_auth_rbac import patch_user, register
from test_learning_features import add_word
from test_reading import readers

READING = "/api/reading"
IMPORT = f"{READING}/import-text"


def test_custom_passage_migration_preserves_rows_ids_sequence_and_indexes(settings):
    legacy_schema = SCHEMA.replace("CHECK(source_kind IN ('ai', 'curated', 'custom'))",
                                   "CHECK(source_kind IN ('ai', 'curated'))")
    insert = """INSERT INTO reading_passages(id, user_id, lang, title, source_kind, slug, last_answers_json,
                                              created_at, updated_at) VALUES (?, ?, 'en', ?, ?, ?, ?, ?, ?)"""
    now = utc_timestamp()
    with connect() as conn:
        conn.executescript(AUTH_SCHEMA + legacy_schema)
        admin_id = seed_auth(conn)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute(insert, (1, admin_id, "Rejected custom", "custom", "", None, now, now))
        conn.execute(insert, (3, admin_id, "Generated", "ai", "", '{"q1": 0}', now, now))
        conn.execute(insert, (5, admin_id, "Curated", "curated", "curated-key", None, now, now))
        conn.execute(insert, (72, admin_id, "Deleted", "ai", "", None, now, now))
        conn.execute("DELETE FROM reading_passages WHERE id = 72")
        before = [dict(row) for row in conn.execute("SELECT * FROM reading_passages ORDER BY id")]

    init_db()
    with connect() as conn:
        assert [dict(row) for row in conn.execute("SELECT * FROM reading_passages ORDER BY id")] == before
        cursor = conn.execute(insert, (None, admin_id, "Imported", "custom", "", None, now, now))
        assert cursor.lastrowid == 73
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute(insert, (None, admin_id, "Invalid", "invalid", "", None, now, now))
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            conn.execute(insert, (None, admin_id, "Duplicate", "curated", "curated-key", None, now, now))
        assert {row["name"] for row in conn.execute("PRAGMA index_list(reading_passages)")} == {
            "reading_passages_by_user", "reading_passages_public", "reading_passages_slug_unique",
        }
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        rootpage = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = 'reading_passages'").fetchone()[0]
    init_db()
    with connect() as conn:
        assert conn.execute("SELECT rootpage FROM sqlite_master WHERE name = 'reading_passages'").fetchone()[0] == rootpage
        assert conn.execute("SELECT source_kind FROM reading_passages WHERE id = 73").fetchone()[0] == "custom"


def test_import_text_is_private_local_and_bounded(readers):
    _, owner_info, reader, reader_info = readers
    notable = add_word("Papyrus")
    add_word("papy", lang="en")
    add_word("obscurity", owner_id=owner_info["id"])
    add_word("the")
    first = "The PAPYRUS held a page of obscurity."
    second = "The lamp on the bench was the only light in the room."
    long_paragraph = "Another short sentence is here for the reading exercise. " * 25
    payload = {"lang": "en", "title": "Pasted passage", "text": f" {first}\r\n\r\n{second}\n{long_paragraph}"}
    response = reader.post(IMPORT, json=payload)
    assert response.status_code < 300, response.text
    record = response.json()
    assert (record["title"], record["source_label"], record["source_kind"], record["style"], record["is_public"]) == (
        "Pasted passage", "自定义文本", "custom", "daily_article", False,
    )
    assert record["user_id"] == reader_info["id"]
    assert record["questions"] == [] and record["question_count"] == 0
    assert notable in record["target_word_ids"]
    assert {"papy", "obscurity", "the"}.isdisjoint(word["text"] for word in record["target_words"])
    segments = record["segments"]
    assert [segment["index"] for segment in segments] == list(range(len(segments)))
    assert [segment["text"] for segment in segments[:2]] == [first, second]
    assert all(0 < len(segment["text"]) <= 480 for segment in segments)
    assert all(segment["text"].endswith(".") for segment in segments)
    assert " ".join(segment["text"] for segment in segments[2:]) == long_paragraph.strip()
    assert reader.get(f"{READING}?scope=mine&source_kind=custom").json()["total"] == 1
    assert readers[0].get(f"{READING}/{record['id']}").status_code == 404
    assert reader.get("/api/auth/me").json()["ai_used_today"] == 0
    for text in ("Too short", " " * 25, "a" * 12001):
        assert reader.post(IMPORT, json=dict(payload, text=text)).status_code == 422


def test_import_text_preserves_content_when_lines_exceed_segment_limit(readers):
    owner = readers[0]
    text = "\n".join(f"Line {index} " + "書" * 170 for index in range(65))
    response = owner.post(IMPORT, json={"lang": "ja", "title": "書", "text": text, "source_label": "ノート"})
    assert response.status_code < 300, response.text
    record = response.json()
    assert (record["length"], record["source_label"]) == ("extra_long", "ノート")
    assert 0 < len(record["segments"]) <= 40
    assert max(len(segment["text"]) for segment in record["segments"]) <= 480
    assert "".join("".join(segment["text"].split()) for segment in record["segments"]) == "".join(text.split())


@pytest.fixture
def question_gateway(settings, monkeypatch):
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr("test-key"))
    monkeypatch.setattr(settings, "LLM_TEXT_MODEL", "reading-test-model")
    original_client = httpx.AsyncClient
    calls = []
    faults = {}

    def handle(request):
        payload = json.loads(request.content)
        inputs = json.loads(payload["messages"][1]["content"])
        calls.append((payload, inputs))
        if faults.get("upstream"):
            return httpx.Response(503)
        questions = []
        for index in range(inputs["question_count"]):
            kinds = inputs["question_types"]
            kind = kinds[index % len(kinds)]
            target = inputs["words"][0]["text"] if kind in {"cloze", "vocab_context"} else ""
            prompt, options = "文章提到了什么？", ["纸张", "雨", "桥", "花园"]
            if kind == "cloze":
                prompt, options = "The ____ was stored safely inside the box.", [target, "letter", "picture", "key"]
            questions.append(dict(id=f"q{index}", type=kind, prompt=prompt, options=options, answer_index=0,
                                  segment_index=0, target_word=target, explanation_zh="参考原文。"))
        content = json.dumps({"questions": questions, "title": "Do not overwrite", "segments": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs))
    return calls, faults


def test_on_demand_questions_authorization_regeneration_and_quota(readers, client, question_gateway):
    owner, _, visitor, visitor_info = readers
    calls, faults = question_gateway
    add_word("papyrus")
    response = owner.post(IMPORT, json={"lang": "en", "title": "The box",
                                       "text": "The papyrus was stored safely inside the box."})
    assert response.status_code < 300, response.text
    passage = response.json()
    path = f"{READING}/{passage['id']}"
    questions = f"{path}/questions"
    assert visitor.post(questions, json={}).status_code == 403
    patch_user(client, visitor_info, permissions_override=["ai.story"], daily_ai_quota_override=10)
    assert visitor.post(questions, json={}).status_code == 403
    patch_user(client, visitor_info, permissions_override=["vocab.read", "ai.story"], daily_ai_quota_override=10)
    assert visitor.post(questions, json={}).status_code == 404
    client.patch(path, json={"is_public": True}).raise_for_status()
    assert visitor.post(questions, json={}).status_code == 403
    assert owner.post(questions, json={"question_count": "3"}).status_code == 422
    assert not calls
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 0

    response = owner.post(questions, json={})
    assert response.status_code == 200, response.text
    generated = response.json()
    assert generated["question_count"] == 5
    assert {item["type"] for item in generated["questions"]} == {"cloze", "vocab_context", "comprehension", "true_false"}
    assert generated["title"] == passage["title"] and generated["segments"] == passage["segments"]
    assert len(calls) == 1
    payload, inputs = calls[0]
    assert (payload["reasoning_effort"], payload["max_tokens"]) == ("low", 6000)
    assert inputs["passage"]["segments"] == generated["segments"]
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 1

    owner.post(f"{path}/submit", json={"answers": {"q0": 0}}).raise_for_status()
    faults["upstream"] = True
    assert owner.post(questions, json={}).status_code == 502
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 1
    assert owner.get(path).json()["last_answers"] == {"q0": 0}
    faults.clear()
    client.patch(path, json={"is_public": False}).raise_for_status()
    response = client.post(questions, json={"question_types": ["comprehension"], "question_count": 3})
    assert response.status_code == 200, response.text
    persisted = owner.get(path).json()
    assert persisted["question_count"] == 3
    assert all(persisted[field] is None for field in ("last_answers", "last_score", "last_total"))


def test_custom_passage_without_targets_generates_comprehension_questions(readers, question_gateway):
    owner = readers[0]
    calls, _ = question_gateway
    response = owner.post(IMPORT, json={"lang": "en", "title": "No catalog matches", "text": "Qzxplm! Qzxplm! Qzxplm!"})
    assert response.status_code < 300, response.text
    passage = response.json()
    assert passage["target_words"] == []
    response = owner.post(f"{READING}/{passage['id']}/questions", json={"question_types": ["cloze"], "question_count": 3})
    assert response.status_code == 200, response.text
    assert set(calls[0][1]["question_types"]) == {"comprehension", "true_false"}
    assert {question["type"] for question in response.json()["questions"]} == {"comprehension", "true_false"}
