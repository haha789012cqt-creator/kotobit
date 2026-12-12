"""Only the configured owner can stream the active study edition."""

import hashlib
import os

import pytest
from app.db import connect
from app.packs import import_pack_dict
from fastapi.testclient import TestClient
from test_auth_rbac import patch_user, register
from test_review_resume_browser import url as url  # noqa: PLC0414 - shared fixture

DECK = "anime-kusuriya"


def book(settings, body=b"movie"):
    key = hashlib.sha256(body).hexdigest()
    path = settings.DATA_DIR / "rotation" / "objects" / f"{key}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return {
        "number": 1,
        "title": "第一话",
        "source": "https://www.bilibili.com/video/BV15R3u62EwT/?p=1",
        "creator": "UP",
        "asset": key,
        "size": len(body),
        "duration_ms": 8000,
        "cues": [{"start_ms": 2000, "end_ms": 6000, "words": ["薬草"]}],
    }


def seed():
    with connect() as db:
        import_pack_dict(
            db,
            {
                "schema": "kotobit-pack-v1",
                "deck": {"id": DECK, "name": "Example", "lang": "ja", "category": "anime"},
                "words": [{"text": "薬草", "lang": "ja", "reading": "やくそう", "meaning_zh": "药草"}],
            },
        )


def publish(settings, entry, prev=""):
    from app.private_library import activate

    return activate(settings, {"deck_id": DECK, "title": "第二季", "episodes": [entry], "previous": prev})


def test_owner_session_and_http_ranges(client, settings):
    seed()
    episode = book(settings)
    publish(settings, episode)
    path = "/api/private-series/media/" + episode["asset"]
    result = client.get(path, headers={"Range": "bytes=1-3"})
    assert result.status_code == 206 and result.content == b"ovi"
    assert result.headers["cache-control"] == "private, no-store"
    assert client.get("/media/rotation/objects/" + episode["asset"] + ".mp4").status_code == 404
    assert client.get("/api/private-series/current").json()["episodes"] == [episode]
    assert client.get("/api/private-series/current").headers["cache-control"] == "private, no-store"
    assert (
        next(d for d in client.get("/api/decks").json() if d["id"] == DECK)["meta"]["private_series"]["title"]
        == "第二季"
    )
    with TestClient(client.app) as guest:
        assert guest.get(path).status_code == 401
    other, user = register(client.app, "18519909112")
    patch_user(client, user, permissions_override=["vocab.read", "admin.access"])
    filtered = "/api/words?deck_id=" + DECK + "&recordings=season"
    assert client.get(filtered).json()["items"][0]["text"] == "薬草"
    assert other.get(filtered).status_code == 404
    assert other.get(path).status_code == 404
    assert other.get("/api/private-series/current").status_code == 404
    assert all("private_series" not in d["meta"] for d in other.get("/api/decks").json())


def test_atomic_replacement_keeps_previous_until_success(client, settings):
    from app.private_library import current

    seed()
    a = book(settings)
    b = book(settings, b"next movie")
    publish(settings, a)
    before = current(settings)
    path = "/api/private-series/media/"
    revision = before["revision"]
    for invalid in [
        dict(b, asset="../other"),
        dict(b, size=1),
        dict(b, cues=[dict(b["cues"][0], end_ms=8001)]),
        dict(b, cues=[dict(b["cues"][0], words=["没收录"])]),
    ]:
        with pytest.raises(ValueError):
            publish(settings, invalid, revision)
        assert current(settings) == before
    with pytest.raises(ValueError):
        publish(settings, b, "")
    assert client.get(path + a["asset"]).status_code == 200
    assert client.get(path + b["asset"]).status_code == 404
    publish(settings, b, revision)
    assert client.get(path + a["asset"]).status_code == 404
    assert client.get(path + b["asset"]).content == b"next movie"
    assert not (settings.DATA_DIR / "rotation" / "objects" / (a["asset"] + ".mp4")).exists()


def test_changed_file_never_goes_live(client, settings):
    seed()
    a = book(settings)
    path = settings.DATA_DIR / "rotation" / "objects" / (a["asset"] + ".mp4")
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError):
        publish(settings, a)
    assert client.get("/api/private-series/current").status_code == 404


@pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Needs Chrome and a production SPA")
def test_private_series_can_seek_from_a_card_and_resume_a_full_episode(url, settings, admin_credentials):
    from app.config import PROJECT_DIR

    pw = pytest.importorskip("playwright.sync_api")
    seed()
    payload = (PROJECT_DIR / "frontend/src/assets/guest-scenes/guest-kosys-phone.mp4").read_bytes()
    ep = book(settings, payload)
    ep["duration_ms"] = 5667
    ep["cues"] = [{"start_ms": 1100, "end_ms": 3100, "words": ["薬草"]}]
    publish(settings, ep)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as b:
        page = b.new_page(viewport={"width": 360, "height": 810}, reduced_motion="reduce")
        page.set_default_timeout(6000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        requests = []
        page.on("request", lambda r: requests.append(r.url) if "/private-series/media/" in r.url else None)
        page.goto(url + "/#vocab?deck=" + DECK + "&view=season")
        shelf = page.get_by_role("region", name="本期放映")
        shelf.wait_for()
        assert not requests
        shelf.get_by_role("button", name="播放整集").click()
        player = shelf.locator("video")
        page.wait_for_function('document.querySelector(".private-screen video")?.readyState >= 2')
        player.evaluate("v=>{v.pause();v.currentTime=2.25;}")
        page.wait_for_function('!document.querySelector(".private-screen video").seeking')
        shelf.get_by_role("button", name="收起整集").click()
        shelf.get_by_role("button", name="播放整集").click()
        page.wait_for_function('document.querySelector(".private-screen video")?.currentTime >= 2')
        page.goto(url + "/#vocab?deck=" + DECK + "&word=薬草")
        excerpt = page.get_by_role("region", name="本集对白")
        excerpt.get_by_role("button", name="播放本句").click()
        page.wait_for_function('document.querySelector(".private-line video")?.currentTime >= 1.1')
        page.wait_for_function(
            'document.querySelector(".private-line video")?.paused && document.querySelector(".private-line video").currentTime >=3'
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_broken_library_does_not_reveal_itself_or_break_regular_decks(client, settings):
    seed()
    entry = book(settings)
    publish(settings, entry)
    assert client.head("/api/private-series/media/" + entry["asset"]).status_code == 200
    (settings.DATA_DIR / "rotation" / "current.json").write_text("{")
    assert client.get("/api/private-series/current").status_code == 404
    assert client.get("/api/private-series/media/" + entry["asset"]).status_code == 404
    assert all("private_series" not in d["meta"] for d in client.get("/api/decks").json())
