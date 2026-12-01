import errno
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from app import tts
from test_ai_and_packs import _archive, _pack, _upload
from test_ai_history import IMAGE, _history, _image, gateway
from test_auth_rbac import register


RESERVE = 1024 * 1024


@pytest.fixture(autouse=True)
def configure_reserve(monkeypatch):
    monkeypatch.setenv("MEDIA_MIN_FREE_BYTES", str(RESERVE))


@pytest.fixture
def free(monkeypatch):
    remaining = [10 * RESERVE]
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=remaining[0]))
    return remaining


def test_zip_checks_unique_referenced_bytes_before_extraction_and_keeps_existing_data(client, settings, free, monkeypatch):
    pack = _pack(media=True)
    assets = {"media/a.mp3": b"a" * 4096, "media/nested/b.png": b"b" * 4096}
    original = _upload(client, "original.zip", _archive(pack, assets))
    assert original.status_code == 200
    pack["deck"]["name"] = "Replacement"
    pack["words"][0]["meaning_zh"] = "new meaning"
    free[0] = RESERVE + 8191
    attempted = []
    source_open = ZipFile.open
    def observe(archive, name, mode="r", *args, **kwargs):
        if mode == "r" and getattr(name, "filename", "").startswith("media/"):
            attempted.append(name.filename)
        return source_open(archive, name, mode, *args, **kwargs)
    monkeypatch.setattr(ZipFile, "open", observe)
    changed = _upload(client, "new.zip", _archive(pack, {**assets, "media/a.mp3": b"c" * 4096}))
    assert changed.status_code == 507, changed.text
    assert "媒体" in changed.json()["detail"]
    assert not attempted
    restored = client.get("/api/packs/export/clip-demo").json()
    assert restored["deck"]["name"] == "Clip Demo" and restored["words"][0]["meaning_zh"] == "花絮"
    assert client.get("/media/clips/clip-demo/media/a.mp3").content == assets["media/a.mp3"]
    assert not list(settings.DATA_DIR.glob(".pack-*"))

    # One referenced file used twice counts once. Unreferenced ZIP members consume no media space.
    free[0] = RESERVE + 8192
    pack["words"][0]["examples"].append({**pack["words"][0]["examples"][0], "external_key": "cue-2"})
    assert _upload(client, "fits.zip", _archive(pack, {**assets, "unused.mp4": b"z"*20000})).is_success
    free[0] = 1
    assert _upload(client, "text.zip", _archive(_pack(), {})).is_success
    assert _upload(client, "text.json", json.dumps(_pack()).encode()).is_success


def test_real_no_space_during_publish_rolls_back_changed_files_and_catalog(client, settings, free, monkeypatch):
    pack = _pack(media=True)
    assets = {"media/a.mp3": b"original audio", "media/nested/b.png": b"old image"}
    assert _upload(client, "initial.zip", _archive(pack, assets)).is_success
    replace = Path.replace
    def lose_space(path, dest):
        if path.name.startswith("media-") and dest.name == "b.png":
            raise OSError(errno.ENOSPC, "full")
        return replace(path, dest)
    monkeypatch.setattr(Path, "replace", lose_space)
    pack["deck"]["name"] = "Wrong title"
    result = _upload(client, "again.zip", _archive(pack, {name:b"changed" for name in assets}))
    assert result.status_code == 507
    assert client.get("/media/clips/clip-demo/media/a.mp3").content == b"original audio"
    assert client.get("/api/packs/export/clip-demo").json()["deck"]["name"] == "Clip Demo"


def test_low_space_skips_new_tts_upstream_but_serves_cached_audio(client, settings, free, monkeypatch):
    calls = []
    async def synthesize(text, voice, path):
        calls.append(text)
        path.write_bytes(b"ID3 saved")
    monkeypatch.setattr(tts, "_save_audio", synthesize)
    payload = {"text":"word one", "lang":"en"}
    old = client.post("/api/tts", json=payload).json()
    free[0] = RESERVE
    cached = client.post("/api/tts", json=payload)
    assert cached.json() == {**old, "cached":True}
    assert client.get(cached.json()["audio_url"]).content == b"ID3 saved"
    failure = client.post("/api/tts", json={**payload, "text":"word two"})
    assert failure.status_code == 507 and calls == ["word one"]
    assert not list(settings.media_dir.rglob("*.tmp"))


def test_tts_stops_cleanly_when_space_disappears_mid_stream(client, settings, free, monkeypatch):
    import edge_tts
    class FakeSpeech:
        def __init__(self, *args, **kwargs): pass
        async def stream(self):
            yield {"type":"audio", "data":b"x"*65536}
            free[0] = RESERVE
            yield {"type":"audio", "data":b"y"*65536}
        async def save(self, path):
            with open(path, "wb") as out:
                async for row in self.stream():
                    out.write(row["data"])
    monkeypatch.setattr(edge_tts, "Communicate", FakeSpeech)
    assert client.post("/api/tts", json={"lang":"en","text":"stream"}).status_code == 507
    assert not list(settings.media_dir.rglob("*.tmp")) and not list(settings.media_dir.rglob("*.mp3"))


def test_thumbnail_can_be_omitted_without_losing_translation_or_history(client, settings, gateway, free):
    gateway(IMAGE)
    free[0] = RESERVE
    response = _image(client)
    assert response.status_code == 200, response.text
    item, = _history(client)["items"]
    assert item["thumbnail_url"] == "" and item["result"]["translation"] == response.json()["translation"]
    assert not list((settings.media_dir / "history").rglob("*.png"))


def test_storage_view_is_admin_only_and_reports_free_reserve_and_headroom(client, free):
    free[0] = RESERVE + 512
    endpoint = "/api/admin/storage"
    response = client.get(endpoint)
    assert response.status_code == 200, response.text
    assert response.json() == {"free_bytes":RESERVE+512, "reserve_bytes":RESERVE, "media_available_bytes":512}
    free[0] = 1
    assert client.get(endpoint).json()["media_available_bytes"] == 0
    member, _ = register(client.app, "18217778123")
    assert member.get(endpoint).status_code == 403
    assert client.post("/api/auth/logout").is_success
    assert client.get(endpoint).status_code == 401


def test_concurrent_media_writers_share_the_remaining_budget(settings, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event
    from app.media_storage import MediaCapacityError, media_write

    root = settings.DATA_DIR
    root.mkdir(exist_ok=True)
    first = root / "first.bin"
    second = root / "second.bin"
    entered, release, waiting = Event(), Event(), Event()
    def remaining(path):
        return SimpleNamespace(free=RESERVE + 8 - sum(p.stat().st_size for p in (first, second) if p.exists()))
    monkeypatch.setattr(shutil, "disk_usage", remaining)
    def write_one():
        with media_write(root, 8):
            entered.set()
            assert release.wait(2)
            first.write_bytes(b"12345678")
    def write_two():
        waiting.set()
        with media_write(root, 8):
            second.write_bytes(b"abcdefgh")
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(write_one)
        assert entered.wait(2)
        b = pool.submit(write_two)
        assert waiting.wait(2)
        try:
            with pytest.raises(TimeoutError):
                b.result(.1)
        finally:
            release.set()
        a.result()
        with pytest.raises(MediaCapacityError):
            b.result()
    assert not second.exists()


def test_external_usage_crossing_reserve_before_commit_restores_pack(client, settings, monkeypatch):
    pack = _pack(media=True)
    assets = {"media/a.mp3": b"original audio", "media/nested/b.png": b"old image"}
    assert _upload(client, "original.zip", _archive(pack, assets)).is_success
    free_values = iter((10 * RESERVE, RESERVE - 1))
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=next(free_values)))
    pack["deck"]["name"] = "Cancelled"
    result = _upload(client, "next.zip", _archive(pack, {p: b"new" for p in assets}))
    assert result.status_code == 507
    assert client.get("/api/packs/export/clip-demo").json()["deck"]["name"] == "Clip Demo"
    assert client.get("/media/clips/clip-demo/media/nested/b.png").content == b"old image"
    assert not list(settings.DATA_DIR.glob(".pack-*"))


def test_successful_stream_keeps_all_audio_and_ignores_timing_metadata(client, settings, free, monkeypatch):
    import edge_tts
    body = b"ID3" + b"x" * 70000
    class FakeSpeech:
        def __init__(self, *args, **kwargs): pass
        async def stream(self):
            yield {"type":"audio", "data":body}
            yield {"type":"WordBoundary", "text":"hello"}
            yield {"type":"audio", "data":b"tail"}
    monkeypatch.setattr(edge_tts, "Communicate", FakeSpeech)
    result = client.post("/api/tts", json={"lang":"en","text":"complete"})
    assert result.status_code == 200
    assert client.get(result.json()["audio_url"]).content == body + b"tail"
    assert not list(settings.media_dir.rglob("*.tmp"))
