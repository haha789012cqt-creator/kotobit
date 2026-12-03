import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.auth import seed_auth
from app.config import BACKEND_DIR, Settings
from app.db import AUTH_SCHEMA, SCHEMA, connect, init_db, utc_timestamp
from app.fsrs import LEARNING, NEW, RELEARNING, REVIEW
from test_auth_rbac import patch_user, register

READING = "/api/reading"
GENERATE = f"{READING}/generate"
DECK = "lantern-lab"
DEFAULT_REQUEST = {"lang": "en", "deck_id": DECK, "word_count": 5, "question_count": 4}


@pytest.fixture
def readers(client):
    owner, owner_info = register(client.app, "18217778517")
    visitor, visitor_info = register(client.app, "18217778518")
    patch_user(client, owner_info, permissions_override=["vocab.read", "ai.story"], daily_ai_quota_override=10)
    patch_user(client, visitor_info, permissions_override=["vocab.read"], daily_ai_quota_override=10)
    return owner, owner_info, visitor, visitor_info


@pytest.fixture
def word_scope(readers):
    _, owner, _, visitor = readers
    now = utc_timestamp()
    with connect() as conn:
        conn.executemany(
            "INSERT INTO decks(id, name, lang, owner_user_id, created_at, updated_at) VALUES (?, ?, 'mixed', ?, ?, ?)",
            [(DECK, "Lantern Lab", None, now, now), ("private-lab", "Private Lab", visitor["id"], now, now)],
        )

        def add(text, position, lang="en", creator=None, deck=DECK):
            word_id = conn.execute(
                "INSERT INTO words(lang, text, meaning_zh, owner_user_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (lang, text, "词义", creator, now, now),
            ).lastrowid
            conn.execute("INSERT INTO deck_words VALUES (?, ?, ?)", (deck, word_id, position))
            return word_id

        ids = {
            "review": add("review", 50), "new": add("lantern", 20), "due": add("signal", 10),
            "lapsed": add("trail", 20), "learning": add("camp", 30), "relearning": add("light", 40),
            "ja": add("夜空", 0, lang="ja"), "private": add("secret", 0, creator=visitor["id"]),
            "outside": add("outside", 0, deck="private-lab"),
        }
        future = utc_timestamp(datetime.now(UTC) + timedelta(days=1))
        past = utc_timestamp(datetime.now(UTC) - timedelta(days=1))
        conn.executemany(
            "INSERT INTO user_review_states(user_id, word_id, state, lapses, due_at) VALUES (?, ?, ?, ?, ?)",
            [(owner["id"], ids[key], state, lapses, due_at) for key, state, lapses, due_at in (
                ("review", REVIEW, 0, future), ("new", NEW, 0, past), ("due", REVIEW, 0, past),
                ("lapsed", REVIEW, 1, future), ("learning", LEARNING, 0, future),
                ("relearning", RELEARNING, 0, future),
            )] + [(visitor["id"], ids["review"], REVIEW, 0, past)],
        )
    return ids


@pytest.fixture
def gateway(settings, monkeypatch):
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
        target, *rest = [word["text"] for word in inputs["words"]]
        result = {
            "title": "A night hike", "title_zh": None,
            "segments": [
                {"index": "0", "speaker": "Alice", "voice_gender": " Female ",
                 "text": f"I packed a {target} for the hike.", "translation_zh": "我为徒步做了准备。"},
                {"index": 1, "speaker": "Ben", "voice_gender": "M", "text": ", ".join(rest) + "."},
            ],
            "questions": [
                {"id": "q1", "type": "CLOZE", "segment_index": "0", "target_word": target,
                 "prompt": "填空：I packed a ____ for the hike.",
                 "options": ["bottle", target, "chair", "ladder"], "answer_index": "1", "explanation_zh": "原文用词。"},
                {"id": "q2", "type": "Vocab Context", "segment_index": 0, "target_word": target,
                 "prompt": f"这里的 {target} 是什么意思？", "options": ["甲", "乙", "丙", "丁"],
                 "answer_index": -1, "explanation_zh": "根据上下文。"},
                {"id": "q3", "type": "comprehension", "segment_index": None,
                 "prompt": "他们在做什么？", "options": ["睡觉", "阅读", "游泳", "准备徒步"], "answer_index": 99,
                 "explanation_zh": "他们在为徒步做准备。"},
                {"id": "q4", "type": "true/false", "prompt": "他们没有打算去徒步。",
                 "options": ["True", "False"], "answer_index": 1, "explanation_zh": "原文提到了徒步。"},
            ],
        }
        if faults.get("capitalized_target"):
            result["segments"][0]["text"] = f"{target.capitalize()} was packed for the hike."
        if faults.get("split_segment"):
            result["segments"][0]["text"] = "A bright moon lit the trail. " * 21 + f"We packed a {target}."
        if faults.get("long_segment"):
            result["segments"][0]["text"] *= 100
        if "question_types" not in inputs:
            result.pop("questions")
        elif "passage" in inputs and faults.get("stage_two"):
            return httpx.Response(503)
        else:
            selected = [index for index, kind in enumerate(("cloze", "vocab_context", "comprehension", "true_false"))
                        if kind in inputs["question_types"]]
            result["questions"] = [result["questions"][index].copy() for index in selected]
            result["questions"] = (result["questions"] * inputs["question_count"])[:inputs["question_count"]]
            if faults.get("options"):
                result["questions"][0]["options"] = [target]
            if faults.get("blank_option"):
                result["questions"][2]["options"].insert(1, " ")
                result["questions"][2]["answer_index"] = 2
            if faults.get("missing_cloze_excerpt"):
                result["questions"][0].update(prompt="填空", segment_index=None)
        if "passage" in inputs:
            result.update(title="Do not overwrite the passage", segments=[])
        content = f"```json\n{json.dumps(result, ensure_ascii=False)}\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    return calls, faults


def generate(session, **changes):
    response = session.post(GENERATE, json={**DEFAULT_REQUEST, **changes})
    assert response.status_code == 200, response.text
    return response.json()


def test_default_llm_timeout_is_120_seconds(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    assert Settings(_env_file=None).LLM_TIMEOUT_SECONDS == 120


@pytest.mark.parametrize(("length", "lang"), [
    ("short", "en"), ("medium", "en"), ("long", "en"), (None, "en"),
    ("extra_long", "en"), ("extra_long", "ja"),
])
def test_generation_length_controls_gateway_calls_and_persists(readers, word_scope, gateway, length, lang):
    owner, *_ = readers
    detail = generate(owner, lang=lang, deck_id=DECK if lang == "en" else None,
                      **({"length": length} if length else {}))
    assert detail["length"] == (length or "medium")
    summary = owner.get(READING).json()["items"][0]
    assert summary["length"] == detail["length"]
    assert summary["source_kind"] == detail["source_kind"] == "ai"
    assert summary["source_label"] == detail["source_label"] == ""
    with connect() as conn:
        stored = conn.execute("SELECT length, source_kind FROM reading_passages WHERE id = ?", (detail["id"],))
        assert tuple(stored.fetchone()) == (detail["length"], "ai")
    assert owner.get(f"{READING}/{detail['id']}").json() == detail
    calls, _ = gateway
    if length == "short":
        [(payload, inputs)] = calls
        assert payload["max_tokens"] == 6000 and "reasoning_effort" not in payload
        assert inputs["question_count"] == 4 and "passage" not in inputs
    else:
        (stage_one, passage_input), (stage_two, question_input) = calls
        expected_tokens = [14000, 7000] if length == "extra_long" else [8000, 6000]
        assert [stage_one["max_tokens"], stage_two["max_tokens"]] == expected_tokens
        assert stage_one["reasoning_effort"] == stage_two["reasoning_effort"] == "low"
        if length == "extra_long":
            instruction = stage_one["messages"][0]["content"]
            expected = {"en": "650 to 850 English word", "ja": "1200 to 1500 Japanese character"}
            assert expected[lang] in instruction
            assert expected["ja" if lang == "en" else "en"] not in instruction
        assert "question_types" not in passage_input and "question_count" not in passage_input
        assert question_input["words"] == passage_input["words"]
        assert question_input["question_count"] == 4
        assert question_input["question_types"] == [question["type"] for question in detail["questions"]]
        assert question_input["passage"] == {key: detail[key] for key in ("title", "title_zh", "segments")}
        assert detail["title"] == "A night hike"
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 1


def test_long_generation_splits_before_grounding_questions(readers, word_scope, gateway):
    owner, *_ = readers
    gateway[1].update(split_segment=True, missing_cloze_excerpt=True)
    detail = generate(owner, length="long", selection_mode="custom",
                      word_ids=[word_scope[key] for key in ("new", "due", "learning", "review")])
    first, second, third = detail["segments"]
    assert [segment["index"] for segment in detail["segments"]] == [0, 1, 2]
    assert first["text"].endswith("lit the trail.")
    assert all(0 < len(segment["text"]) <= 550 for segment in (first, second))
    assert second["text"].endswith(f"We packed a {detail['target_words'][0]['text']}.")
    assert third["speaker"] == "Ben"
    assert gateway[0][1][1]["passage"]["segments"] == detail["segments"]
    assert detail["questions"][0]["segment_index"] == 1
    assert detail["questions"][0]["prompt"].endswith("We packed a ____.")


def test_english_cloze_and_vocab_context_match_capitalized_occurrence(readers, word_scope, gateway):
    owner, *_ = readers
    gateway[1].update(capitalized_target=True, missing_cloze_excerpt=True)
    detail = generate(owner, length="short")
    cloze, vocab, *_ = detail["questions"]
    assert cloze["segment_index"] == vocab["segment_index"] == 0
    assert cloze["prompt"] == "填空：____ was packed for the hike."


def test_reading_length_migration_defaults_existing_passages_to_short(settings):
    legacy_schema = SCHEMA.replace("    length TEXT NOT NULL DEFAULT 'short',\n", "")
    with connect() as conn:
        conn.executescript(AUTH_SCHEMA + legacy_schema)
        assert "length" not in {row["name"] for row in conn.execute("PRAGMA table_info(reading_passages)")}
        user_id = seed_auth(conn)
        now = utc_timestamp()
        conn.execute("INSERT INTO reading_passages (user_id, lang, title, created_at, updated_at) "
                     "VALUES (?, 'en', 'Legacy passage', ?, ?)", (user_id, now, now))
    init_db()
    init_db()
    with connect() as conn:
        row = conn.execute("SELECT title, length FROM reading_passages").fetchone()
        assert tuple(row) == ("Legacy passage", "short")


def test_reading_source_migration_defaults_existing_passages_to_ai(settings):
    source_columns = ("    source_kind ", "    source_label ", "    slug ")
    legacy_schema = "\n".join(line for line in SCHEMA.splitlines() if not line.startswith(source_columns))
    with connect() as conn:
        conn.executescript(AUTH_SCHEMA + legacy_schema)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(reading_passages)")}
        assert columns.isdisjoint({"source_kind", "source_label", "slug"})
        user_id = seed_auth(conn)
        now = utc_timestamp()
        conn.execute("INSERT INTO reading_passages (user_id, lang, title, created_at, updated_at) "
                     "VALUES (?, 'en', 'Legacy passage', ?, ?), (?, 'ja', 'Another passage', ?, ?)",
                     (user_id, now, now, user_id, now, now))

    init_db()
    init_db()
    with connect() as conn:
        rows = conn.execute("SELECT title, source_kind, source_label, slug FROM reading_passages ORDER BY id")
        assert [tuple(row) for row in rows] == [("Legacy passage", "ai", "", ""), ("Another passage", "ai", "", "")]


def test_list_filters_by_source_kind(client, readers, word_scope, gateway):
    owner, owner_info, visitor, _ = readers
    ai_passage = generate(owner)
    now = utc_timestamp()
    with connect() as conn:
        curated_id = conn.execute(
            """INSERT INTO reading_passages (user_id, lang, title, source_kind, source_label, is_public,
                                              created_at, updated_at)
               VALUES (?, 'en', 'Curated passage', 'curated', 'Lab collection', 1, ?, ?)""",
            (owner_info["id"], now, now),
        ).lastrowid

    assert client.patch(f"{READING}/{ai_passage['id']}", json={"is_public": True}).status_code == 200
    assert visitor.get(READING, params={"scope": "public"}).json()["total"] == 2
    for kind, passage_id, label in (("curated", curated_id, "Lab collection"), ("ai", ai_passage["id"], "")):
        response = visitor.get(READING, params={"scope": "public", "source_kind": kind})
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 1
        [item] = response.json()["items"]
        assert (item["id"], item["source_kind"], item["source_label"]) == (passage_id, kind, label)
    assert visitor.get(READING, params={"source_kind": "unknown"}).status_code == 422


@pytest.fixture
def curated_passage():
    return {
        "slug": "lantern-hike", "lang": "en", "style": "story", "length": "extra_long",
        "difficulty": "advanced", "source_label": "精选阅读", "title": "The Lantern Hike", "title_zh": "提灯徒步",
        "segments": [{"index": 0, "speaker": "", "voice_gender": "female", "text": "We packed a lantern.",
                      "translation_zh": "我们带了一盏灯。"}],
        "questions": [
            {"id": f"q{index}", "type": "comprehension", "prompt": "带了什么？", "segment_index": 0,
             "target_word": "", "options": ["灯", "椅子", "桌子", "盒子"], "answer_index": 0,
             "explanation_zh": "原文提到了灯。"}
            for index in range(1, 4)
        ],
        "target_words": ["LANTERN", "missing", "secret", "夜空"],
    }


def run_reading_import(*paths: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "app.import_reading", *paths], cwd=BACKEND_DIR,
                          capture_output=True, text=True, timeout=15)


def test_import_reading_cli_upserts_and_exposes_curated_passages(client, readers, word_scope, tmp_path, curated_passage):
    owner, owner_info, visitor, _ = readers
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    first.write_text(json.dumps([curated_passage]), encoding="utf-8")
    second.write_text(json.dumps({"passages": [dict(curated_passage, slug="another-hike")]}), encoding="utf-8")
    result = run_reading_import(first, second)
    assert result.returncode == 0, result.stderr
    assert all(text in result.stdout for text in ("lantern-hike", "another-hike", "Imported 2 curated"))

    filters = {"scope": "public", "source_kind": "curated"}
    listing = visitor.get(READING, params=filters).json()
    assert listing["total"] == 2
    passage = listing["items"][-1]
    url = f"{READING}/{passage['id']}"
    detail = visitor.get(url).json()
    assert detail["user_id"] == client.get("/api/auth/me").json()["id"]
    assert detail["source_kind"] == "curated" and detail["is_public"] is True
    assert detail["length"] == "extra_long"
    assert detail["source_label"] == curated_passage["source_label"]
    assert detail["target_word_ids"] == [word_scope["new"]]
    assert detail["target_words"] == [dict(word_id=word_scope["new"], text="lantern", reading="", meaning_zh="词义")]

    with connect() as conn:
        conn.execute("UPDATE reading_passages SET user_id = ?, is_public = 0 WHERE id = ?",
                     (owner_info["id"], detail["id"]))
    revised = dict(curated_passage, title="Revised Hike", source_label="新版精选", deck_id=DECK,
                   deck_name="Lantern Lab", topic="Hiking", target_words=[{"text": "SIGNAL", "meaning_zh": "unused"}])
    revised["segments"] = [dict(curated_passage["segments"][0], text="We packed a signal light.")]
    revised["questions"] = [dict(question, prompt="为什么带灯？") for question in curated_passage["questions"]]
    first.write_text(json.dumps({"passages": [revised]}), encoding="utf-8")
    result = run_reading_import(first)
    assert result.returncode == 0, result.stderr
    updated = visitor.get(url).json()
    assert updated["created_at"] == detail["created_at"]
    assert updated["updated_at"] > detail["updated_at"]
    assert updated["user_id"] == owner_info["id"]
    for key in ("title", "source_label", "deck_id", "deck_name", "topic", "segments", "questions"):
        assert updated[key] == revised[key]
    assert updated["target_word_ids"] == [word_scope["due"]]
    assert updated["target_words"][0]["meaning_zh"] == "词义"
    for reader in (owner, visitor):
        listing = reader.get(READING, params=filters).json()
        assert listing["total"] == 2 and listing["items"][-1]["id"] == detail["id"]


@pytest.mark.parametrize(("field", "bad_value"), [("segments", []), ("questions", []), ("slug", " ")])
def test_import_reading_cli_rejects_invalid_passages(client, tmp_path, curated_passage, field, bad_value):
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps([curated_passage, dict(curated_passage, **{field: bad_value})]), encoding="utf-8")
    result = run_reading_import(path)
    assert result.returncode == 1
    assert path.name in result.stderr and field in result.stderr and "Traceback" not in result.stderr
    assert client.get(READING).json()["total"] == 0


def test_import_reading_cli_fails_cleanly_without_users(settings, tmp_path, curated_passage):
    path = tmp_path / "passages.json"
    path.write_text(json.dumps([curated_passage]), encoding="utf-8")
    result = run_reading_import(path)
    assert result.returncode == 1
    assert "no users" in result.stderr.lower() and "Traceback" not in result.stderr


def test_import_reading_cli_uses_first_user_when_no_admin_exists(readers, tmp_path, curated_passage):
    with connect() as conn:
        conn.execute("UPDATE users SET role_id = 'user' WHERE role_id = 'admin'")
        first_user_id = conn.execute("SELECT min(id) FROM users").fetchone()[0]
    path = tmp_path / "passages.json"
    path.write_text(json.dumps([curated_passage]), encoding="utf-8")
    result = run_reading_import(path)
    assert result.returncode == 0, result.stderr
    with connect() as conn:
        row = conn.execute("SELECT user_id FROM reading_passages WHERE slug = ?", (curated_passage["slug"],)).fetchone()
        assert row["user_id"] == first_user_id


def test_smart_picker_prioritizes_own_due_learning_and_lapsed_over_new(readers, word_scope, gateway):
    owner, *_ = readers
    priority = {word_scope[key] for key in ("due", "learning", "relearning", "lapsed")}
    chosen = generate(owner)["target_word_ids"]
    assert set(chosen[:4]) == priority
    assert chosen[4] == word_scope["new"]


def test_range_uses_deck_order_then_word_id_and_excludes_invisible_words(readers, word_scope, gateway):
    owner, *_ = readers
    result = generate(owner, selection_mode="range", range_start=1, range_end=5, word_count=4)
    assert set(result["target_word_ids"]) == {word_scope[key] for key in ("new", "lapsed", "learning", "relearning")}
    assert result["deck_name"] == "Lantern Lab"
    tie_slice = generate(owner, selection_mode="range", range_start=1, range_end=3)
    assert set(tie_slice["target_word_ids"]) == {word_scope["new"], word_scope["lapsed"]}
    empty = owner.post(GENERATE, json={**DEFAULT_REQUEST, "selection_mode": "range", "range_end": 1})
    assert empty.status_code == 422 and empty.json()["detail"] == "Not enough matching words in this scope"


def test_deck_random_respects_deck_language_and_visibility(readers, word_scope, gateway):
    owner, *_ = readers
    result = generate(owner, selection_mode="deck_random", word_count=12)
    assert set(result["target_word_ids"]) == {word_scope[key] for key in (
        "due", "new", "lapsed", "learning", "relearning", "review",
    )}
    assert owner.post(GENERATE, json={**DEFAULT_REQUEST, "deck_id": "private-lab"}).status_code == 404
    too_few = owner.post(GENERATE, json={**DEFAULT_REQUEST, "lang": "ja"})
    assert too_few.status_code == 422 and too_few.json()["detail"] == "Not enough matching words in this scope"


def test_custom_preserves_order_and_rejects_invalid_members(readers, word_scope, gateway):
    owner, *_ = readers
    chosen = [word_scope[key] for key in ("review", "new", "due", "lapsed")]
    result = generate(owner, selection_mode="custom", word_ids=chosen)
    assert result["target_word_ids"] == chosen
    assert [target["word_id"] for target in result["target_words"]] == chosen
    for invalid in ([*chosen[:3], word_scope[key]] for key in ("outside", "private", "ja", "review")):
        assert owner.post(GENERATE, json={**DEFAULT_REQUEST, "selection_mode": "custom", "word_ids": invalid}).status_code == 422
    assert owner.post(GENERATE, json={**DEFAULT_REQUEST, "selection_mode": "custom", "word_ids": chosen[:3]}).status_code == 422


def test_generate_normalizes_output_and_consumes_one_reading_quota(client, readers, word_scope, gateway):
    owner, info, *_ = readers
    patch_user(client, info, permissions_override=["vocab.read", "ai.story"], daily_ai_quota_override=1)
    detail = generate(owner, length="short", style="anime_dialogue", topic="夜行", difficulty="intermediate")
    calls, _ = gateway
    payload, inputs = calls[0]
    assert payload["model"] == "reading-test-model" and payload["max_tokens"] == 6000
    assert (inputs["topic"], inputs["deck_name"], inputs["style"]) == ("夜行", "Lantern Lab", "anime_dialogue")
    assert detail["title_zh"] == "" and detail["segments"][1]["translation_zh"] == ""
    assert [segment["index"] for segment in detail["segments"]] == [0, 1]
    assert [segment["voice_gender"] for segment in detail["segments"]] == ["female", "male"]
    assert [question["type"] for question in detail["questions"]] == [
        "cloze", "vocab_context", "comprehension", "true_false",
    ]
    assert [question["answer_index"] for question in detail["questions"]] == [1, 0, 3, 1]
    assert detail["questions"][3]["options"] == ["正确 (True)", "错误 (False)"]
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 1
    with connect() as conn:
        assert [tuple(row) for row in conn.execute("SELECT feature, pending FROM ai_usage_logs")] == [("reading", 0)]
    assert owner.post(GENERATE, json=DEFAULT_REQUEST).status_code == 429
    assert len(calls) == 1


def test_generation_requires_both_permissions_and_nonzero_quota(client, readers, word_scope, gateway):
    owner, info, visitor, _ = readers
    assert visitor.post(GENERATE, json=DEFAULT_REQUEST).status_code == 403
    patch_user(client, info, permissions_override=["ai.story"], daily_ai_quota_override=1)
    assert owner.post(GENERATE, json=DEFAULT_REQUEST).status_code == 403
    patch_user(client, info, permissions_override=["vocab.read", "ai.story"], daily_ai_quota_override=0)
    assert owner.post(GENERATE, json=DEFAULT_REQUEST).status_code == 429
    assert gateway[0] == []


def test_generation_repairs_choices_and_cloze_evidence(readers, word_scope, gateway):
    owner, *_ = readers
    gateway[1].update(blank_option=True, missing_cloze_excerpt=True)
    detail = generate(owner)
    cloze, _, comprehension, _ = detail["questions"]
    assert cloze["segment_index"] == 0 and cloze["prompt"] == "填空：I packed a ____ for the hike."
    assert comprehension["options"][comprehension["answer_index"]] == "阅读"


def test_generation_uses_requested_question_types_and_unique_ids(readers, word_scope, gateway):
    owner, *_ = readers
    detail = generate(owner, word_ids=[], question_types=["true_false"], question_count=3)
    assert len(detail["questions"]) == 3
    assert {question["type"] for question in detail["questions"]} == {"true_false"}
    assert len({question["id"] for question in detail["questions"]}) == 3


@pytest.mark.parametrize(("fault", "expected_calls"), [("options", 2), ("long_segment", 1), ("stage_two", 2)])
def test_unusable_generation_releases_quota_and_does_not_persist(readers, word_scope, gateway, fault, expected_calls):
    owner, *_ = readers
    gateway[1][fault] = True
    assert owner.post(GENERATE, json=DEFAULT_REQUEST).status_code == 502
    assert len(gateway[0]) == expected_calls
    assert owner.get("/api/auth/me").json()["ai_used_today"] == 0
    assert owner.get(READING).json() == {"items": [], "total": 0}
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM ai_usage_logs").fetchone()[0] == 0


def test_list_detail_and_admin_publication_isolate_users(client, readers, word_scope, gateway):
    owner, _, visitor, _ = readers
    first, second = generate(owner), generate(owner, deck_id=None)
    url = f"{READING}/{first['id']}"
    assert owner.get(url).json() == first
    assert visitor.get(url).status_code == 404
    assert client.get(url).status_code == 404
    assert visitor.get(READING).json() == {"items": [], "total": 0}
    listing = owner.get(READING, params={"scope": "mine", "lang": "en", "limit": 1, "offset": 1}).json()
    assert listing["total"] == 2 and [item["id"] for item in listing["items"]] == [first["id"]]
    assert owner.get(READING).json()["items"][0]["id"] == second["id"]
    assert "questions" not in listing["items"][0] and listing["items"][0]["question_count"] == 4
    assert listing["items"][0]["target_words"] == first["target_words"]
    assert listing["items"][0]["target_word_count"] == len(first["target_words"])
    assert owner.patch(url, json={"is_public": True}).status_code == 403
    assert client.patch(url, json={"is_public": True}).json()["is_public"] is True
    assert visitor.get(url).json()["id"] == first["id"]
    assert visitor.get(READING, params={"scope": "mine"}).json()["total"] == 0
    assert visitor.get(READING, params={"scope": "public", "deck_id": DECK}).json()["total"] == 1
    assert visitor.get(READING, params={"lang": "ja"}).json()["total"] == 0
    assert client.patch(url, json={"is_public": False}).json()["is_public"] is False
    assert visitor.get(url).status_code == 404


def test_submit_grades_every_type_and_keeps_each_learners_public_attempt_private(client, readers, word_scope, gateway):
    owner, _, visitor, _ = readers
    detail = generate(owner)
    url = f"{READING}/{detail['id']}"
    submit_url = f"{url}/submit"
    attempt = {"q1": 1, "q2": 1, "q3": 3, "q4": 1}
    assert visitor.post(submit_url, json={"answers": attempt}).status_code == 404
    report = owner.post(submit_url, json={"answers": attempt}).json()
    assert (report["passage_id"], report["score"], report["total"]) == (detail["id"], 3, 4)
    assert report["results"] == [
        {"question_id": question["id"], "chosen_index": attempt[question["id"]],
         "correct_index": question["answer_index"], "is_correct": question["id"] != "q2",
         "explanation_zh": question["explanation_zh"]} for question in detail["questions"]
    ]
    assert client.patch(url, json={"is_public": True}).status_code == 200
    public_report = visitor.post(submit_url, json={"answers": {"q2": 0}}).json()
    assert public_report["score"] == 1 and public_report["results"][0]["chosen_index"] is None
    assert visitor.get(url).json()["last_answers"] == {"q2": 0}
    own_library = visitor.get(READING, params={"scope": "studied"}).json()
    assert own_library["total"] == 1 and own_library["items"][0]["last_score"] == 1
    assert client.get(url).json()["last_answers"] is None
    assert client.get(READING, params={"scope": "studied"}).json()["total"] == 0
    assert owner.post(submit_url, json={"answers": {"q4": 2}}).status_code == 422
    updated = owner.get(url).json()
    assert (updated["last_answers"], updated["last_score"], updated["last_total"]) == (attempt, 3, 4)


def test_only_owner_or_admin_can_delete(client, readers, word_scope, gateway):
    owner, _, visitor, _ = readers
    url = f"{READING}/{generate(owner)['id']}"
    assert visitor.delete(url).status_code == 404
    assert client.patch(url, json={"is_public": True}).status_code == 200
    assert visitor.delete(url).status_code == 403
    assert owner.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    private_url = f"{READING}/{generate(owner)['id']}"
    assert client.delete(private_url).status_code == 204
    assert owner.get(private_url).status_code == 404


def test_curated_video_lesson_round_trips_window_and_filters_the_library(client, tmp_path, curated_passage):
    source = tmp_path / "video-lessons.json"
    window = {"episode_id": "ep02", "start_ms": 302000, "end_ms": 334000}
    video = dict(curated_passage, slug="station-announcement", deck_id="anime-kosys", episode_window=window)
    source.write_text(json.dumps([curated_passage, video]))
    assert run_reading_import(source).returncode == 0
    items = client.get(READING, params={"video_only": "true"}).json()["items"]
    assert len(items) == 1 and items[0]["has_episode"]
    path = f"{READING}/{items[0]['id']}"
    assert client.get(path).json()["episode_window"] == window
    video["episode_window"]["end_ms"] = 10
    source.write_text(json.dumps([video]))
    assert run_reading_import(source).returncode != 0
    assert client.get(path).json()["episode_window"]["end_ms"] == 334000


def test_bundled_scene_lesson_timings_survive_import_and_detail(client):
    source = BACKEND_DIR.parent / "packs" / "kosys_scene_lessons.json"
    result = run_reading_import(source)
    assert result.returncode == 0, result.stderr
    expected = {p["title"]: p for p in json.loads(source.read_text())["passages"]}
    timed = evidence = 0
    for item in client.get(READING, params={"video_only": "true"}).json()["items"]:
        lesson = client.get(f"{READING}/{item['id']}").json()
        assert lesson["segments"] == expected[item["title"]]["segments"]
        timed += sum("start_ms" in seg for seg in lesson["segments"])
        evidence += sum("start_ms" in lesson["segments"][q["segment_index"]] for q in lesson["questions"])
    assert (timed, evidence) == (31, 18)


@pytest.mark.parametrize(("window", "timing"), [
    (None, {"start_ms": 100, "end_ms": 200}),
    ((100, 200), {"start_ms": 120}),
    ((100, 200), {"end_ms": 120}),
    ((100, 200), {"start_ms": True, "end_ms": 200}),
    ((100, 200), {"start_ms": "100", "end_ms": 200}),
    ((100, 200), {"start_ms": 140, "end_ms": 140}),
    ((100, 200), {"start_ms": 160, "end_ms": 130}),
    ((100, 200), {"start_ms": 99, "end_ms": 160}),
    ((100, 200), {"start_ms": 100, "end_ms": 201}),
])
def test_curated_segment_timing_requires_a_complete_range_inside_its_scene(curated_passage, window, timing):
    from pydantic import ValidationError
    from app.import_reading import CuratedPassage

    curated_passage["segments"][0].update(timing)
    if window:
        curated_passage.update(deck_id="anime-kosys", episode_window={
            "episode_id": "ep01", "start_ms": window[0], "end_ms": window[1],
        })
    with pytest.raises(ValidationError):
        CuratedPassage.model_validate(curated_passage)


def test_startup_backfills_only_missing_matching_lines_and_preserves_saved_answers(client, readers, tmp_path):
    from fastapi.testclient import TestClient

    source = BACKEND_DIR.parent / "packs" / "kosys_scene_lessons.json"
    canonical = json.loads(source.read_text())["passages"]
    legacy = json.loads(source.read_text())["passages"][:3]
    for lesson in legacy:
        for segment in lesson["segments"]:
            segment.pop("start_ms", None)
            segment.pop("end_ms", None)
    # A site may correct a translation or independently re-time or replace a line.
    first = legacy[0]["segments"]
    first[0]["translation_zh"] = "站内修订的译文"
    first[1].update(start_ms=72600, end_ms=75700)
    first[2]["text"] = "局部修订过的另一句台词"
    legacy[1]["episode_window"]["episode_id"] = "alternate-cut"
    imported = tmp_path / "legacy-scenes.json"
    imported.write_text(json.dumps(legacy, ensure_ascii=False))
    assert run_reading_import(imported).returncode == 0
    with connect() as db:
        rows = db.execute("SELECT id,updated_at,quiz_revision FROM reading_passages ORDER BY id").fetchall()
        db.execute("UPDATE reading_passages SET is_public=0 WHERE id=?", (rows[2]["id"],))
    learner = readers[2]
    url = f"{READING}/{rows[0]['id']}"
    learner.post(url + "/submit", json={"answers": {"q1": 1}}).raise_for_status()
    before = learner.get(url).json()
    with TestClient(client.app):
        after = learner.get(url).json()
    expected = legacy[0]["segments"]
    for index in (0, 3, 4, 5):
        original = canonical[0]["segments"][index]
        expected[index].update(start_ms=original["start_ms"], end_ms=original["end_ms"])
    assert after["segments"] == expected
    assert {k: v for k, v in after.items() if k != "segments"} == {k: v for k, v in before.items() if k != "segments"}
    for row, lesson in zip(rows[1:], legacy[1:]):
        assert client.get(f"{READING}/{row['id']}").json()["segments"] == lesson["segments"]
    with connect() as db:
        db.execute("""CREATE TRIGGER fail_repeated_backfill BEFORE UPDATE OF segments_json ON reading_passages
                   BEGIN SELECT RAISE(ABORT, 'already backfilled'); END""")
    with TestClient(client.app):
        assert learner.get(url).json() == after


def test_question_edits_reset_visible_grade_and_keep_prior_version_private(client, readers, word_scope, gateway):
    from app.db import connect, init_db

    owner, owner_info, visitor, _ = readers
    detail = generate(owner)
    url = f"{READING}/{detail['id']}"
    client.patch(url, json={"is_public": True}).raise_for_status()
    legacy_answers = {"q1": 1}
    with connect() as db:
        db.execute("UPDATE reading_passages SET last_answers_json=?,last_score=1,last_total=4 WHERE id=?",
                   (json.dumps(legacy_answers), detail["id"]))
    init_db()
    assert owner.get(url).json()["last_answers"] == legacy_answers
    assert visitor.get(url).json()["last_answers"] is None
    visitor.post(url + "/submit", json={"answers": {"q2": 0}}).raise_for_status()
    revised = [dict(q) for q in detail["questions"]]
    revised[0]["prompt"] += "（新版）"
    with connect() as db:
        db.execute("UPDATE reading_passages SET questions_json=? WHERE id=?", (json.dumps(revised), detail["id"]))
    assert owner.get(url).json()["quiz_revision"] == 2
    rejected = visitor.post(url + "/submit", json={"answers": {"q2": 0}, "expected_revision": 1})
    assert rejected.status_code == 409
    for session in (owner, visitor):
        assert session.get(url).json()["last_score"] is None
    with connect() as db:
        count = db.execute("SELECT count(*) FROM reading_quiz_attempts WHERE passage_id=?", (detail["id"],)).fetchone()[0]
        assert count == 2
    owner.post(url + "/submit", json={"answers": {"q1": 1}}).raise_for_status()
    assert owner.get(url).json()["last_score"] == 1
    client.patch(url, json={"is_public": False}).raise_for_status()
    assert visitor.get(READING, params={"scope": "studied"}).json()["total"] == 0
