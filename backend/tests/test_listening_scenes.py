"""Word-level external scene references and the original recording filters."""

import json
import os
import re

import pytest
from app.config import PROJECT_DIR
from app.db import connect
from app.packs import import_pack_dict
from test_review_resume_browser import url as url  # noqa: PLC0414 - shared pytest fixture

WORKS = {
    "anime-frieren-s1": "frieren",
    "anime-kusuriya": "kusuriya",
    "anime-korekaite": "korekaite",
    "anime-seitokai-ana": "seitokai_ana",
}


def pack(deck):
    return json.loads((PROJECT_DIR / "packs" / f"anime_{WORKS[deck]}_pack.json").read_text())


def test_anchors_are_real_words_in_their_own_books():
    index = json.loads((PROJECT_DIR / "backend/app/listening_scenes.json").read_text())
    assert index.keys() == WORKS.keys()
    for key, videos in index.items():
        words = {w["text"] for w in pack(key)["words"]}
        assert any("bvid" in v for v in videos)
        seen = set()
        for v in videos:
            assert ("bvid" in v) != ("youtube_id" in v)
            if "bvid" in v:
                assert re.fullmatch(r"BV[0-9A-Za-z]{10}", v["bvid"])
            else:
                assert re.fullmatch(r"[a-zA-Z0-9_-]{11}", v["youtube_id"])
            assert v["cues"] and v["title"]
            for start, end, terms, description in v["cues"]:
                assert 0 <= start < end <= v["duration"] and 2 <= end - start <= 24
                assert description and terms and set(terms) <= words
                for word in terms:
                    k = (word, v.get("bvid") or v.get("youtube_id"), start)
                    assert k not in seen
                    seen.add(k)


@pytest.mark.parametrize("key", WORKS)
def test_spoken_filter_is_applied_before_search_and_pagination(client, key):
    with connect() as db:
        import_pack_dict(db, pack(key), keep_existing_words=True)
    deck = next(d for d in client.get("/api/decks").json() if d["id"] == key)
    index = deck["meta"]["recordings"]
    assert index and all(c["kind"] == "spoken" for items in index.values() for c in items)
    for scope in ("bili", "voices"):
        expected = {
            word for word, clips in index.items() if scope == "voices" or any(c.get("bvid") for c in clips)
        }
        params = {"recordings": scope, "deck_id": key, "limit": 13}
        seen = []
        for off in range(0, len(expected), 13):
            data = client.get("/api/words", params=dict(params, offset=off)).json()
            assert data["total"] == len(expected)
            seen.extend(w["text"] for w in data["items"])
        assert set(seen) == expected and len(seen) == len(expected)
        assert seen[0] in [
            row["text"] for row in client.get("/api/words", params=dict(params, q=seen[0])).json()["items"]
        ]
    assert client.get("/api/words", params={"recordings": "bili"}).status_code == 422
    assert client.get("/api/words", params={"recordings": "bili", "deck_id": "missing"}).status_code == 404
    assert client.get("/api/words", params={"deck_id": key}).json()["total"] == deck["word_count"]
    cards = client.get("/api/review/quiz", params={"deck_id": key, "limit": 100, "video_only": True}).json()
    assert set(index) <= {c["text"] for c in cards}
    if key == "anime-frieren-s1":
        assert next(c for c in cards if c["text"] == "記憶")["video_cue"]["bvid"] == "BV17F4m157Kg"


@pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Needs Chrome and the SPA bundle")
@pytest.mark.parametrize("width", [360, 1280])
def test_word_clips_are_opt_in_and_change_with_the_card(url, admin_credentials, width):
    pw = pytest.importorskip("playwright.sync_api")
    with connect() as db:
        for key in WORKS:
            import_pack_dict(db, pack(key), keep_existing_words=True)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": width, "height": 846}, reduced_motion="reduce")
        page.set_default_timeout(5000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        embeds = []

        def player(route):
            embeds.append(route.request.url)
            route.fulfill(content_type="text/html", body="Player")

        page.route("https://player.bilibili.com/**", player)
        page.route("https://www.youtube-nocookie.com/**", player)
        page.goto(url + "/#vocab?deck=anime-frieren-s1&view=bili")
        screen = page.get_by_role("region", name="原声片段")
        screen.wait_for()
        assert not embeds
        screen.get_by_role("button", name="播放 B 站原声").click()
        frame = screen.locator("iframe")
        pw.expect(frame).to_have_attribute(
            "src", re.compile(r"^https://player\.bilibili\.com/player.html\?.*bvid=BV1Jj411m79v.*&t=1&")
        )
        screen.get_by_role("button", name="重播片段").click()
        page.wait_for_function('document.querySelector(".voice-card iframe") !== null')
        screen.get_by_role("button", name="收起播放器").click()
        pw.expect(frame).to_have_count(0)
        screen.get_by_role("button", name="播放 B 站原声").click()
        page.get_by_role("button", name="下一个词", exact=True).click()
        pw.expect(frame).to_have_count(0)
        pw.expect(screen).to_contain_text("仲間")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.goto(url + "/#vocab?deck=anime-korekaite&word=挫折")
        screen.get_by_role("button", name="播放 YouTube 原声").click()
        pw.expect(frame).to_have_attribute("src", re.compile("UcqXeJm6sX4.*start=404&end=417"))
        page.goto(url + "/#vocab?deck=anime-frieren-s1&word=儚い")
        page.locator(".headword-line").filter(has_text="儚い").wait_for()
        pw.expect(screen).to_have_count(0)
        pw.expect(page.locator("iframe")).to_have_count(0)
