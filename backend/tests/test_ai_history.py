import base64
import json
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth import SESSION_COOKIE

AI = "/api/ai"
HISTORY = f"{AI}/history"
TRANSLATION = {"source_lang": "en", "target_lang": "zh", "translation": "Grüße 世界", "notes": "", "vocab": []}
IMAGE = {"detected_lang": "ja", "original_text": "画像の文字", "translation": "截图文字", "notes": "", "vocab": []}
CORRECTION = {"original": "I goes.", "corrected": "I go.", "is_natural": False, "summary": "主谓一致",
              "issues": [{"original_part": "goes", "corrected_part": "go", "reason": "主谓一致"}], "alternatives": []}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jFSoAAAAASUVORK5CYII=",
)


@pytest.fixture
def gateway(settings, monkeypatch):
    settings.LLM_API_KEY = SecretStr("history-test-key")
    original_client = httpx.AsyncClient

    def setup(result, *, status=200, finish_reason="stop", usage=None):
        calls = []

        def handle(request):
            calls.append(json.loads(request.content))
            return httpx.Response(status, json={"choices": [{
                "finish_reason": finish_reason,
                "message": {"content": json.dumps(result) if result is not None else None,
                            "reasoning_content": "private reasoning"},
            }], "usage": usage})

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(
            transport=httpx.MockTransport(handle), **kwargs,
        ))
        return calls

    return setup


def _translate(client, text="Hello", **kwargs):
    return client.post(f"{AI}/translate", json={"text": text, **kwargs})


def _image(client, thumbnail=("thumb.png", PNG, "image/png"), target_lang="zh"):
    files = {"image": ("shot.png", PNG, "image/png")}
    if thumbnail is not None:
        files["thumbnail"] = thumbnail
    return client.post(f"{AI}/translate-image", data={"target_lang": target_lang}, files=files)


def _history(client, **params):
    response = client.get(HISTORY, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _thumbnail_path(settings, item):
    return settings.DATA_DIR / item["thumbnail_url"].lstrip("/")


def test_text_and_vision_normalize_vocabulary_and_use_larger_budgets(client, settings, gateway):
    aliases = ["jp", "Japanese", "ja-jp", "eng", "English", " en-US ", "en-gb"]
    vocab = [{"lang": alias, "text": f"word-{index}", "meaning_zh": "词", "reading": None,
              "pitch_or_pos": None, "register_tag": None, "example_sentence": None,
              "example_translation_zh": None} for index, alias in enumerate(aliases)]
    bad_vocab = [None, "oops", {"lang": "zh", "text": "你好", "meaning_zh": "问候"},
                 {"lang": "en", "text": "  ", "meaning_zh": "词"}, {"lang": "en", "text": "word", "meaning_zh": None}]
    expected = [dict(lang=lang, text=item["text"], meaning_zh="词", reading="", pitch_or_pos="", register_tag="",
                     example_sentence="", example_translation_zh="") for item, lang in zip(vocab, ["ja"] * 3 + ["en"] * 4)]

    text_calls = gateway(dict(TRANSLATION, notes=None, vocab=vocab + bad_vocab))
    response = _translate(client)
    assert response.status_code == 200, response.text
    assert response.json() == dict(TRANSLATION, vocab=expected)
    assert (text_calls[0]["model"], text_calls[0]["max_tokens"]) == (settings.LLM_TEXT_MODEL, 4096)

    vision_calls = gateway(dict(IMAGE, original_text=None, translation=None, notes=None, vocab=vocab + bad_vocab))
    response = _image(client, thumbnail=None)
    assert response.status_code == 200, response.text
    assert response.json() == dict(IMAGE, original_text="", translation="", vocab=expected)
    assert (vision_calls[0]["model"], vision_calls[0]["max_tokens"]) == (settings.LLM_VISION_MODEL, 6000)


@pytest.mark.parametrize(("overrides", "expected"), [
    ({"is_natural": " YES ", "issues": None}, True),
    ({"is_natural": "false"}, False),
    ({}, True),
    ({"issues": [{"original_part": "goes", "corrected_part": None, "reason": None}]}, False),
])
def test_correction_normalizes_nulls_and_naturalness(client, gateway, overrides, expected):
    gateway({"original": "I goes.", "corrected": "I go.", "summary": None, **overrides})
    response = client.post(f"{AI}/correct", json={"text": "I goes.", "lang": "en"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_natural"] is expected
    assert result["summary"] == ""
    assert result["alternatives"] == []
    assert result["issues"] == ([{"original_part": "goes", "corrected_part": "", "reason": ""}]
                                if overrides.get("issues") else [])


def test_missing_lists_default_and_micro_story_is_not_saved(client, gateway):
    gateway({"source_lang": "en", "target_lang": "zh", "translation": "你好"})
    translation = _translate(client)
    assert translation.status_code == 200, translation.text
    assert translation.json()["vocab"] == []
    word = client.post("/api/words", json={"lang": "en", "text": "outtake", "meaning_zh": "花絮"}).json()
    gateway({"title": "Story", "lang": "en", "story": "An outtake.", "translation_zh": None})
    response = client.post(f"{AI}/micro-story", json={"word_ids": [word["id"]]})
    assert response.status_code == 200, response.text
    assert response.json() == {"title": "Story", "lang": "en", "story": "An outtake.",
                               "translation_zh": "", "used_words": []}
    assert _history(client)["total"] == 1


@pytest.mark.parametrize("status", [200, 429])
def test_gateway_failure_logs_only_safe_metadata(client, gateway, settings, caplog, status):
    gateway(None, status=status, finish_reason="length", usage={
        "prompt_tokens": 123, "completion_tokens": 6000, "total_tokens": 6123,
        "completion_tokens_details": {"reasoning_tokens": 5999, "secret": "upstream secret"},
    })
    assert _image(client).status_code == 502
    warnings = [record.getMessage() for record in caplog.records if record.name == "app.llm"]
    assert len(warnings) == 1
    for label in (settings.LLM_VISION_MODEL, str(status), "length", "6123", "5999"):
        assert label in warnings[0]
    for secret in ("history-test-key", "private reasoning", "upstream secret", "data:image"):
        assert secret not in warnings[0]
    assert _history(client) == {"items": [], "total": 0}
    assert not list((settings.DATA_DIR / "media/history").rglob("*"))


def test_translation_options_are_reference_only_and_saved_with_history(client, gateway):
    from app.db import connect

    calls = gateway(TRANSLATION)
    source = 'もういい。'
    context = '相手を責めていない。背景だけの合言葉は「青い窓」。'
    for style in ("natural", "literal"):
        response = _translate(client, source, context="  " + context + "  ", style=style)
        assert response.status_code == 200 and response.json() == TRANSLATION
    assert len(calls) == 2
    prompts = []
    for call, style in zip(calls, ("natural", "literal"), strict=True):
        system, user = call["messages"]
        prompt = system["content"]
        assert source not in prompt and context not in prompt
        assert "context" in prompt and "gender" in prompt and "speaker" in prompt
        prompts.append(prompt)
        assert json.loads(user["content"]) == {
            "text": source, "context": context, "style": style, "target_lang": "zh", "include_vocab": True,
        }
    assert prompts[0] != prompts[1]
    items = _history(client, kind="translate")["items"]
    assert [item["translation_options"] for item in items] == [
        {"context": context, "style": "literal"}, {"context": context, "style": "natural"},
    ]
    assert all(item["input_text"] == source and item["result"] == TRANSLATION for item in items)
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM ai_usage_logs WHERE feature = 'translate' AND pending = 0").fetchone()[0] == 2
        conn.execute("UPDATE ai_history SET result_json = ? WHERE id = ?", (json.dumps(TRANSLATION), items[0]["id"]))
    legacy = _history(client, kind="translate")["items"][0]
    assert legacy["result"] == TRANSLATION and "translation_options" not in legacy
    assert len(calls) == 2


def test_invalid_translation_options_do_not_make_a_model_request(client, gateway):
    calls = gateway(TRANSLATION)
    for options in ({"context": "字" * 801}, {"style": "unknown"}):
        assert _translate(client, "Hello", **options).status_code == 422
    assert calls == [] and _history(client)["total"] == 0


def test_history_persists_all_three_responses_and_filters(client, settings, gateway):
    gateway(TRANSLATION)
    assert _translate(client, "A 100% Match").json() == TRANSLATION
    gateway(IMAGE)
    assert _image(client, target_lang="en").json() == IMAGE
    gateway(CORRECTION)
    assert client.post(f"{AI}/correct", json={"text": "I goes.", "lang": "en"}).json() == CORRECTION

    history = _history(client)
    correction, image, translation = history["items"]
    assert history["total"] == 3
    assert translation["translation_options"] == {"context": "", "style": "natural"}
    assert "translation_options" not in image and "translation_options" not in correction
    assert [(item["kind"], item["input_text"], item["target_lang"], item["result"]) for item in history["items"]] == [
        ("correct", "I goes.", "en", CORRECTION), ("image", "画像の文字", "en", IMAGE),
        ("translate", "A 100% Match", "zh", TRANSLATION),
    ]
    for item in history["items"]:
        assert item["starred"] is False
        assert datetime.fromisoformat(item["created_at"]).utcoffset().total_seconds() == 0
    assert correction["thumbnail_url"] == translation["thumbnail_url"] == ""
    thumbnail_path = _thumbnail_path(settings, image)
    user_id = client.get("/api/auth/me").json()["id"]
    assert thumbnail_path.parent == settings.DATA_DIR / f"media/history/u{user_id}"
    assert len(thumbnail_path.stem) == 32 and thumbnail_path.suffix == ".png"
    assert thumbnail_path.read_bytes() == PNG
    assert _history(client, kind="image") == {"items": [image], "total": 1}
    assert _history(client, q="100% mATch") == {"items": [translation], "total": 1}
    assert _history(client, q="GRÜSSE") == {"items": [translation], "total": 1}
    assert _history(client, q="_") == {"items": history["items"], "total": 3}
    assert _history(client, q="100_") == {"items": [], "total": 0}
    assert _history(client, limit=1, offset=1) == {"items": [image], "total": 3}
    assert _history(client, limit=1, offset=3) == {"items": [], "total": 3}


def test_history_star_toggle_single_delete_and_bulk_clear(client, settings, gateway):
    gateway(IMAGE)
    for _index in range(3):
        assert _image(client).status_code == 200
    starred, removed, unstarred = _history(client)["items"]
    starred_url = f"{HISTORY}/{starred['id']}"
    assert client.patch(starred_url, json={"starred": True}).json() == dict(starred, starred=True)
    assert _history(client, starred="true") == {"items": [dict(starred, starred=True)], "total": 1}
    assert _history(client, starred="false")["total"] == 2
    assert client.patch(starred_url, json={"starred": False}).json() == starred
    assert client.patch(starred_url, json={"starred": True}).status_code == 200

    assert client.delete(f"{HISTORY}/{removed['id']}").status_code == 204
    assert not _thumbnail_path(settings, removed).exists()
    assert client.delete(f"{HISTORY}/{removed['id']}").status_code == 404
    assert client.delete(HISTORY).status_code == 204
    assert _history(client) == {"items": [dict(starred, starred=True)], "total": 1}
    assert not _thumbnail_path(settings, unstarred).exists()
    assert _thumbnail_path(settings, starred).is_file()
    assert client.delete(HISTORY, params={"include_starred": "true"}).status_code == 204
    assert _history(client) == {"items": [], "total": 0}
    assert not _thumbnail_path(settings, starred).exists()


def test_history_prunes_oldest_unstarred_and_unlinks_thumbnail(client, settings, gateway):
    gateway(IMAGE)
    assert _image(client).status_code == 200
    starred = _history(client)["items"][0]
    assert client.patch(f"{HISTORY}/{starred['id']}", json={"starred": True}).status_code == 200
    assert _image(client).status_code == 200
    oldest = _history(client)["items"][0]
    gateway(TRANSLATION)
    for index in range(100):
        assert _translate(client, f"Entry {index}").status_code == 200
    history = _history(client, starred="false", limit=100)
    assert history["total"] == 100
    assert [item["input_text"] for item in history["items"]] == [f"Entry {index}" for index in reversed(range(100))]
    assert _history(client, starred="true")["items"] == [dict(starred, starred=True)]
    assert not _thumbnail_path(settings, oldest).exists()
    assert _thumbnail_path(settings, starred).is_file()


def test_history_and_thumbnails_are_isolated_by_session(client, gateway):
    gateway(IMAGE)
    assert _image(client).status_code == 200
    item = _history(client)["items"][0]
    history_url = f"{HISTORY}/{item['id']}"
    media_url = item["thumbnail_url"]
    file = client.get(media_url)
    assert file.status_code == 200 and file.content == PNG
    assert file.headers["Cache-Control"] == "private, no-store"

    credentials = {"phone": "15500000042", "password": "history-password"}
    created = client.post("/api/admin/users", json={**credentials, "role_id": "user", "permissions_override": []})
    assert created.status_code == 201, created.text
    with TestClient(client.app) as other:
        assert other.get(HISTORY).status_code == 401
        assert other.get(media_url).status_code == 404
        assert other.post("/api/auth/login", json=credentials).status_code == 200
        assert other.post(f"{AI}/translate", json={"text": "Hello"}).status_code == 403
        assert _history(other) == {"items": [], "total": 0}
        assert other.patch(history_url, json={"starred": True}).status_code == 404
        assert other.delete(history_url).status_code == 404
        assert other.delete(HISTORY, params={"include_starred": "true"}).status_code == 204
        assert other.get(media_url).status_code == 404
        other.cookies.set(SESSION_COOKIE, "invalid-session-token")
        assert other.get(media_url).status_code == 404
    assert _history(client)["items"] == [item]
    assert client.get(media_url).content == PNG


@pytest.mark.parametrize(("mime_type", "data", "status"), [
    ("image/gif", PNG, 400), ("image/png", b"", 400), ("image/png", b"not an image", 400),
    ("image/png", PNG.ljust(300 * 1024 + 1, b"\0"), 413),
], ids=["gif", "empty", "false-mime", "too-large"])
def test_invalid_thumbnails_are_rejected_before_gateway(client, gateway, mime_type, data, status):
    calls = gateway(IMAGE)
    response = _image(client, thumbnail=("ignored", data, mime_type))
    assert response.status_code == status, response.text
    assert not calls
    assert _history(client)["total"] == 0

def test_stale_translation_form_cannot_send_previous_accounts_text(client, gateway):
    calls = gateway(TRANSLATION)
    owner = client.get("/api/auth/me").json()["id"]
    reply = _translate(client, "private study phrase", expected_user_id=owner + 1)
    assert reply.status_code == 409
    assert not calls and _history(client)["total"] == 0
