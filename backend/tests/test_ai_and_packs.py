import base64
import io
import json
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings

VOCAB = {
    "lang": "en", "text": "outtake", "reading": "", "pitch_or_pos": "n.",
    "meaning_zh": "花絮", "register_tag": "daily", "example_sentence": "Watch the outtake.",
    "example_translation_zh": "看看这个花絮。",
}
TRANSLATION = {
    "source_lang": "en", "target_lang": "zh", "translation": "看看这个花絮。", "notes": "", "vocab": [VOCAB],
}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jFSoAAAAASUVORK5CYII=",
)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, admin_credentials) -> Iterator[Settings]:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example.test/v1/")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_TEXT_MODEL", "unit-text")
    monkeypatch.setenv("LLM_VISION_MODEL", "unit-vision")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "13")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
def mock_gateway(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[dict[str, Any]]]:
    original_client = httpx.AsyncClient

    def setup(content: str | None, *, status: int = 200, timeout: bool = False) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []

        def handle(request: httpx.Request) -> httpx.Response:
            calls.append(json.loads(request.content))
            assert request.method == "POST"
            assert str(request.url) == "https://llm.example.test/v1/chat/completions"
            assert request.headers["Authorization"] == "Bearer test-key"
            assert request.extensions["timeout"]["read"] == 13
            if timeout:
                raise httpx.ReadTimeout("gateway timeout", request=request)
            return httpx.Response(status, json={"choices": [{"message": {
                "role": "assistant", "reasoning_content": '{"incorrect": true}', "content": content,
            }}]})

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(
            transport=httpx.MockTransport(handle), **kwargs,
        ))
        return calls

    return setup


def test_translate_uses_fenced_content_not_reasoning(client: TestClient, mock_gateway: Callable) -> None:
    calls = mock_gateway("```json\n" + json.dumps(TRANSLATION, ensure_ascii=False) + "\n```")
    response = client.post("/api/ai/translate", json={"text": "Watch the outtake."})
    assert response.status_code == 200, response.text
    assert response.json() == TRANSLATION
    request = calls[0]
    assert (request["model"], request["max_tokens"]) == ("unit-text", 4096)
    assert "only" in request["messages"][0]["content"].lower()
    assert "Watch the outtake." in request["messages"][1]["content"]
    response = client.post("/api/ai/translate", json={"text": "Watch the outtake.", "include_vocab": False})
    assert response.json() == dict(TRANSLATION, vocab=[])


def test_json_extraction_uses_outermost_valid_object() -> None:
    from app.llm import extract_json_object

    assert extract_json_object('intro {broken} ```JSON\n{"items": [{"text": "} {"}]}\n``` tail') == {
        "items": [{"text": "} {"}],
    }
    with pytest.raises(ValueError):
        extract_json_object('```json\n{"value": NaN}\n```')


def test_translate_image_sends_data_uri(client: TestClient, mock_gateway: Callable) -> None:
    result = {"detected_lang": "en", "original_text": "Watch the outtake.", "translation": "見て。",
              "notes": "", "vocab": [VOCAB]}
    calls = mock_gateway(json.dumps(result))
    response = client.post("/api/ai/translate-image", data={"target_lang": "ja"},
                           files={"image": ("shot.png", PNG, "image/png")})
    assert response.status_code == 200, response.text
    assert response.json() == result
    request = calls[0]
    assert (request["model"], request["max_tokens"]) == ("unit-vision", 6000)
    message = request["messages"][1]["content"]
    assert any(part["type"] == "text" and "ja" in part["text"] for part in message)
    assert any(part.get("image_url", {}).get("url") == "data:image/png;base64," + base64.b64encode(PNG).decode()
               for part in message)


@pytest.mark.parametrize(("mime_type", "size", "status"), [
    ("text/plain", 1, 400), ("image/png", 0, 400), ("image/jpeg", 8 * 1024 * 1024 + 1, 413),
])
def test_translate_image_rejects_invalid_upload(
    client: TestClient, mock_gateway: Callable, mime_type: str, size: int, status: int,
) -> None:
    calls = mock_gateway(None)
    response = client.post("/api/ai/translate-image", files={"image": ("shot", b"a" * size, mime_type)})
    assert response.status_code == status, response.text
    assert not calls


def test_correct(client: TestClient, mock_gateway: Callable) -> None:
    result = {"original": "I goes.", "corrected": "I go.", "is_natural": False, "summary": "主谓一致",
              "issues": [{"original_part": "goes", "corrected_part": "go", "reason": "主谓一致"}],
              "alternatives": [{"style": "casual", "sentence": "I'm off.", "translation_zh": "我走啦。"}]}
    calls = mock_gateway(json.dumps(result))
    response = client.post("/api/ai/correct", json={"text": "I goes.", "lang": "en", "context": "casual"})
    assert response.status_code == 200, response.text
    assert response.json() == result
    assert "casual" in calls[0]["messages"][1]["content"]


def _add_word(client: TestClient, lang: str, text: str) -> int:
    response = client.post("/api/words", json={"lang": lang, "text": text, "meaning_zh": "测试"})
    assert response.is_success, response.text
    return response.json()["id"]


def test_micro_story_loads_words_and_infers_language(client: TestClient, mock_gateway: Callable) -> None:
    result = {"title": "The Outtake", "lang": "en", "story": "We saw an outtake.",
              "translation_zh": "我们看了一个花絮。", "used_words": ["outtake"]}
    calls = mock_gateway(json.dumps(result))
    word_id = _add_word(client, "en", "outtake")
    response = client.post("/api/ai/micro-story", json={"word_ids": [word_id]})
    assert response.status_code == 200, response.text
    assert response.json() == result
    payload = json.loads(calls[0]["messages"][1]["content"])
    assert (payload["lang"], payload["level"], payload["words"][0]["text"]) == ("en", "intermediate", "outtake")


def test_micro_story_rejects_missing_mixed_and_invalid_ids(client: TestClient, mock_gateway: Callable) -> None:
    calls = mock_gateway(None)
    en_id = _add_word(client, "en", "outtake")
    ja_id = _add_word(client, "ja", "テスト")
    for payload, status in [({"word_ids": []}, 422), ({"word_ids": [en_id] * 16}, 422),
                            ({"word_ids": [2**63]}, 422), ({"word_ids": [en_id, 1_000_000]}, 404),
                            ({"word_ids": [en_id, ja_id]}, 422), ({"word_ids": [en_id], "lang": "ja"}, 422)]:
        assert client.post("/api/ai/micro-story", json=payload).status_code == status
    assert not calls


def test_unconfigured_gateway_returns_503(client: TestClient, settings: Settings, mock_gateway: Callable) -> None:
    from pydantic import SecretStr

    settings.LLM_API_KEY = SecretStr("")
    calls = mock_gateway(None)
    assert client.post("/api/ai/translate", json={"text": "Hello"}).status_code == 503
    assert not calls


@pytest.mark.parametrize(("content", "status", "timeout"), [
    (None, 200, False), ("not JSON", 200, False), ('{"translation": 1}', 200, False),
    (None, 429, False), (None, 200, True),
])
def test_bad_gateway_responses_return_502(
    client: TestClient, mock_gateway: Callable, content: str | None, status: int, timeout: bool,
) -> None:
    mock_gateway(content, status=status, timeout=timeout)
    response = client.post("/api/ai/translate", json={"text": "Hello"})
    assert response.status_code == 502, response.text
    assert "test-key" not in response.text


def _pack(*, media: bool = False) -> dict[str, Any]:
    example = {"sentence": "Watch the outtake.", "translation_zh": "看看这个花絮。", "external_key": "cue-1",
               "source_type": "drama", "source_title": "Demo", "source_meta": {"start_ms": 900}}
    if media:
        example["media"] = {"audio": "media/a.mp3", "image": "media/nested/b.png", "duration_ms": 900}
    return {"schema": "kotobit-pack-v1", "deck": {"id": "clip-demo", "name": "Clip Demo", "lang": "en",
                                                  "category": "drama", "meta": {"season": 2}},
            "words": [{"lang": "en", "text": "outtake", "meaning_zh": "花絮", "tags": ["scene"],
                       "examples": [example]}]}


def _upload(client: TestClient, name: str, data: bytes) -> httpx.Response:
    return client.post("/api/packs/import", files={"file": (name, data)})


def _archive(data: dict[str, Any], files: dict[str | ZipInfo, bytes], prefix: str = "") -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr(prefix + "pack.json", json.dumps(data))
        for path, content in files.items():
            archive.writestr(prefix + path if isinstance(path, str) else path, content)
    return buffer.getvalue()


def test_import_json_idempotently_and_export(client: TestClient) -> None:
    pack = _pack()
    for _ in range(2):
        response = _upload(client, "clip.json", json.dumps(pack).encode())
        assert response.status_code == 200, response.text
        assert response.json() == {"deck_id": "clip-demo", "words_upserted": 1, "examples_upserted": 1, "media_saved": 0}
    response = client.get("/api/packs/export/clip-demo")
    assert response.status_code == 200, response.text
    exported = response.json()
    assert exported["schema"] == "kotobit-pack-v1"
    assert exported["deck"]["meta"] == pack["deck"]["meta"]
    assert len(exported["words"]) == 1
    word = exported["words"][0]
    assert word["tags"] == ["scene"] and "id" not in word
    assert len(word["examples"]) == 1
    assert word["examples"][0]["source_meta"] == {"start_ms": 900}
    assert _upload(client, "roundtrip.json", response.content).status_code == 200
    assert client.get("/api/packs/export/not-found").status_code == 404


@pytest.mark.parametrize("prefix", ["", "bundle/"])
def test_import_zip_serves_media_and_preserves_paths(client: TestClient, prefix: str) -> None:
    audio = b"ID3 clip content"
    response = _upload(client, "clip.ZIP", _archive(_pack(media=True), {"media/a.mp3": audio,
                                                                       "media/nested/b.png": PNG}, prefix))
    assert response.status_code == 200, response.text
    assert response.json() == {"deck_id": "clip-demo", "words_upserted": 1, "examples_upserted": 1, "media_saved": 1}
    word = client.get("/api/words", params={"deck_id": "clip-demo"}).json()["items"][0]
    example = word["examples"][0]
    assert example["audio_url"] == "/media/clips/clip-demo/media/a.mp3"
    assert client.get(example["audio_url"]).content == audio
    assert client.get(example["image_url"]).content == PNG
    exported = client.get("/api/packs/export/clip-demo").json()["words"][0]["examples"][0]
    assert exported["media"] == {"audio": "clips/clip-demo/media/a.mp3", "image": "clips/clip-demo/media/nested/b.png",
                                 "duration_ms": 900, "mime_audio": "audio/mpeg"}


def test_video_only_zip_serves_seekable_mp4_and_exports_media(client: TestClient) -> None:
    pack = _pack()
    video = "media/demo scene.mp4"
    pack["words"][0]["examples"][0]["media"] = {"video": video, "duration_ms": 2000}
    data = b"mock mp4 content"
    for _ in range(2):
        result = _upload(client, "clip.zip", _archive(pack, {video: data}))
        assert result.status_code == 200, result.text
        assert result.json()["media_saved"] == 1
    word = client.get("/api/words", params={"deck_id": "clip-demo"}).json()["items"][0]
    example, = word["examples"]
    url = "/media/clips/clip-demo/media/demo%20scene.mp4"
    assert example["video_url"] == url
    assert example["audio_url"] is None and example["image_url"] is None
    search_hit, = client.get("/api/examples/search", params={"q": "Watch the outtake"}).json()
    assert search_hit["video_url"] == url
    response = client.get(url, headers={"Range": "bytes=2-7"})
    assert response.status_code == 206 and response.content == data[2:8]
    assert response.headers["content-type"] == "video/mp4"
    exported = client.get("/api/packs/export/clip-demo").json()["words"][0]["examples"][0]
    assert exported["media"]["video"] == "clips/clip-demo/" + video
    assert exported["media"]["duration_ms"] == 2000


def test_partial_zip_reimports_keep_omitted_media_and_clear_explicit_empty_slots(client: TestClient) -> None:
    pack = _pack()
    example = pack["words"][0]["examples"][0]

    def import_media(media, files):
        example["media"] = media
        response = _upload(client, "clip.zip", _archive(pack, files))
        assert response.is_success, response.text
        return client.get("/api/words", params={"deck_id": "clip-demo"}).json()["items"][0]["examples"][0]

    import_media({"audio": "old.ogg", "image": "poster.png", "video": "scene.mp4", "duration_ms": 980,
                  "mime_audio": "audio/ogg"}, {"old.ogg": b"sound", "poster.png": PNG, "scene.mp4": b"movie"})
    sound = import_media({"audio": "new.ogg"}, {"new.ogg": b"new sound"})
    assert sound["video_url"] == "/media/clips/clip-demo/scene.mp4"
    assert sound["image_url"] == "/media/clips/clip-demo/poster.png"
    assert (sound["mime_audio"], sound["duration_ms"]) == ("audio/ogg", 980)
    video = import_media({"video": "new.mp4"}, {"new.mp4": b"new movie"})
    assert video["audio_url"] == "/media/clips/clip-demo/new.ogg"
    cleared = import_media({"image": "", "duration_ms": 0}, {})
    assert cleared["image_url"] is None
    assert cleared["video_url"] == "/media/clips/clip-demo/new.mp4"
    assert (cleared["mime_audio"], cleared["duration_ms"]) == ("audio/ogg", 0)
    empty = import_media({"video": None, "audio": ""}, {})
    assert all(empty[f"{slot}_url"] is None for slot in ("audio", "image", "video"))


@pytest.mark.parametrize(("kind", "path"), [("video", "clip.mp3"), ("audio", "still.png"), ("image", "clip.mp4")])
def test_zip_rejects_mismatched_media_types(client: TestClient, kind: str, path: str) -> None:
    pack = _pack()
    pack["words"][0]["examples"][0]["media"] = {kind: path}
    assert _upload(client, "bad.zip", _archive(pack, {path: b"file"})).status_code == 400
    assert client.get("/api/packs/export/clip-demo").status_code == 404


@pytest.mark.parametrize("suffix", ["json", "zip"])
def test_bulk_import_preserves_existing_word_and_adds_scene(client: TestClient, tmp_path: Path, suffix: str) -> None:
    from app.bulk_import import main

    pack = _pack()
    pack["words"][0].update(reading="original", notes="curated notes")
    assert _upload(client, "clip.json", json.dumps(pack).encode()).is_success
    original = client.get("/api/words", params={"deck_id": "clip-demo"}).json()["items"][0]
    pack["deck"]["id"] = "video-scenes"
    word = pack["words"][0]
    word.update(meaning_zh="影片临时词义", reading="new", notes="", tags=[])
    word["examples"][0].update(external_key="scene-2", sentence="Another outtake.")
    pack["words"].append({"lang": "en", "text": "closeup", "meaning_zh": "特写"})
    path = tmp_path / f"scenes.{suffix}"
    if suffix == "zip":
        word["examples"][0]["media"] = {"video": "scene.mp4"}
        path.write_bytes(_archive(pack, {"scene.mp4": b"video"}))
    else:
        path.write_text(json.dumps(pack), encoding="utf-8")
    for _ in range(2):
        assert main(["--keep-existing-words", str(path)]) == 0
    words = client.get("/api/words", params={"deck_id": "video-scenes"}).json()["items"]
    assert {item["text"] for item in words} == {"outtake", "closeup"}
    enriched = next(item for item in words if item["text"] == "outtake")
    for field in ("id", "meaning_zh", "reading", "notes", "tags", "updated_at"):
        assert enriched[field] == original[field]
    assert len(enriched["examples"]) == 2
    assert set(enriched["deck_ids"]) == {"clip-demo", "video-scenes"}
    if suffix == "zip":
        assert client.get(enriched["examples"][1]["video_url"]).content == b"video"


@pytest.mark.parametrize("path", ["../outside.mp3", "/absolute.mp3", "C:/absolute.mp3", "media\\bad.mp3"])
def test_import_rejects_unsafe_zip_entries(client: TestClient, settings: Settings, path: str) -> None:
    response = _upload(client, "bad.zip", _archive(_pack(), {path: b"unused"}))
    assert response.status_code == 400, response.text
    assert list((settings.media_dir / "clips").iterdir()) == []


def test_import_rejects_zip_symlink(client: TestClient) -> None:
    member = ZipInfo("media/link.mp3")
    member.create_system = 3
    member.external_attr = (stat.S_IFLNK | 0o777) << 16
    response = _upload(client, "bad.zip", _archive(_pack(), {member: b"outside.mp3"}))
    assert response.status_code == 400, response.text


def test_import_rolls_back_new_media_and_database(client: TestClient, settings: Settings) -> None:
    response = _upload(client, "broken.zip", _archive(_pack(media=True), {"media/a.mp3": b"partly valid"}))
    assert response.status_code == 400, response.text
    assert client.get("/api/packs/export/clip-demo").status_code == 404
    assert client.get("/api/words", params={"q": "outtake"}).json()["total"] == 0
    assert list((settings.media_dir / "clips").iterdir()) == []
    assert {path.name for path in settings.DATA_DIR.iterdir()} <= {"media", "kotobit.db", "kotobit.db-shm", "kotobit.db-wal"}


def test_failed_reimport_preserves_existing_media(client: TestClient, settings: Settings) -> None:
    pack = _pack(media=True)
    image = "media/nested/b.png"
    assert _upload(client, "clip.zip", _archive(pack, {"media/a.mp3": b"old", image: PNG})).is_success
    assert _upload(client, "clip.zip", _archive(pack, {"media/a.mp3": b"new"})).status_code == 400
    assert (settings.media_dir / "clips/clip-demo/media/a.mp3").read_bytes() == b"old"


def test_import_rejects_symlink_in_destination(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (settings.media_dir / "clips/clip-demo").symlink_to(outside, target_is_directory=True)
    response = _upload(client, "bad.zip", _archive(_pack(media=True), {"media/a.mp3": b"bad",
                                                                         "media/nested/b.png": PNG}))
    assert response.status_code == 400, response.text
    assert not list(outside.iterdir())
    assert client.get("/api/packs/export/clip-demo").status_code == 404


def test_import_rolls_back_after_partially_publishing_media(client: TestClient, settings: Settings) -> None:
    pack = _pack(media=True)
    files = {"media/a.mp3": b"old", "media/nested/b.png": PNG}
    assert _upload(client, "clip.zip", _archive(pack, files)).is_success
    clip_dir = settings.media_dir / "clips/clip-demo/media"
    (clip_dir / "nested/b.png").unlink()
    (clip_dir / "nested/b.png").mkdir()
    pack["deck"]["name"] = "Change to roll back"
    response = _upload(client, "clip.zip", _archive(pack, {**files, "media/a.mp3": b"new"}))
    assert response.status_code == 400
    assert (clip_dir / "a.mp3").read_bytes() == b"old"
    assert client.get("/api/packs/export/clip-demo").json()["deck"]["name"] == "Clip Demo"


def test_import_rejects_referenced_media_with_unsafe_suffix(client: TestClient, settings: Settings) -> None:
    pack = _pack(media=True)
    pack["words"][0]["examples"][0]["media"]["image"] = "media/page.html"
    response = _upload(client, "bad.zip", _archive(pack, {"media/a.mp3": b"clip", "media/page.html": b"hello"}))
    assert response.status_code == 400
    assert list((settings.media_dir / "clips").iterdir()) == []


def test_pack_size_limits(client: TestClient) -> None:
    assert _upload(client, "large.json", b" " * (50 * 1024**2 + 1)).status_code == 413
    entries = {f"extra/{index}.txt": b"" for index in range(2000)}
    assert _upload(client, "many.zip", _archive(_pack(), entries)).status_code == 400
    assert _upload(client, "expanded.zip", _archive(_pack(), {"extra": b"\0" * (60 * 1024**2)})).status_code == 400


@pytest.mark.parametrize(("name", "data"), [("pack.txt", b"{}"), ("pack.zip", b"not a zip"),
                                          ("pack.json", b"not JSON"), ("pack.json", b"[]"), ("pack.json", b"{}")])
def test_bad_pack_returns_400(client: TestClient, name: str, data: bytes) -> None:
    assert _upload(client, name, data).status_code == 400


BUILDER = Path(__file__).resolve().parents[2] / "tools/clip_pack_builder.py"


def test_clip_pack_builder_help() -> None:
    result = subprocess.run([sys.executable, str(BUILDER), "--help"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "--zh-srt" in result.stdout


@pytest.mark.parametrize("with_translation", [True, False])
def test_clip_pack_builder_round_trip(client: TestClient, tmp_path: Path, with_translation: bool) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, check=True)
    if not {"libwebp", "libmp3lame"} <= set(encoders.stdout.split()):
        pytest.skip("ffmpeg build lacks libwebp or libmp3lame")
    video = tmp_path / "demo.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=3:r=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "mpeg4", str(video)], check=True)
    srt, zh_srt, words, output = [tmp_path / name for name in ("dialog.srt", "zh.srt", "words.json", "demo.zip")]
    srt.write_text("1\n00:00:00,200 --> 00:00:01,100\nWatch the outtake. What a take!\n\n"
                   "2\n00:00:01,300 --> 00:00:02,100\nOuttakes only.\n", encoding="utf-8")
    zh_srt.write_text("8\n00:00:00,300 --> 00:00:01,050\n看看这个花絮。\n", encoding="utf-8")
    words.write_text(json.dumps([{"text": "outtake", "meaning_zh": "花絮"},
                                 {"text": "take", "meaning_zh": "镜头"}]), encoding="utf-8")
    invocation = [sys.executable, str(BUILDER), "--video", str(video), "--srt", str(srt),
                  "--words", str(words), "--deck-id", "from-video", "--deck-name", "Video", "--lang", "en",
                  "--output", str(output)]
    if with_translation:
        invocation.extend(["--zh-srt", str(zh_srt)])
    built = subprocess.run(invocation, capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    with ZipFile(output) as archive:
        assert len(archive.namelist()) == 3
        assert any(path.endswith(".webp") for path in archive.namelist())
        assert any(path.endswith(".mp3") for path in archive.namelist())
    response = _upload(client, output.name, output.read_bytes())
    assert response.status_code == 200, response.text
    assert response.json()["examples_upserted"] == 2
    exported = client.get("/api/packs/export/from-video").json()
    example = exported["words"][0]["examples"][0]
    assert example["translation_zh"] == ("看看这个花絮。" if with_translation else "（未提供中文字幕）")
    frame = client.get("/media/" + example["media"]["image"]).content
    assert frame[:4] == b"RIFF" and frame[8:12] == b"WEBP"
    assert client.get("/media/" + example["media"]["audio"]).content.startswith(b"ID3")
