"""Public catalog discovery, playback entry points and per-user bookmarks in Chrome."""
import json
import os
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.mark.parametrize("width", [390, 1280])
def test_anime_works_come_first_and_resume_the_previous_word(width):
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    anime = {"lang": "ja", "category": "anime", "is_public": True, "word_count": 2}
    local = {**anime, "id": "anime-kosys", "name": "《こうしす！》· 铁路公司的职场日语", "meta": {"has_local_video": True}}
    official = {**anime, "id": "fixture-trailer", "name": "《漫画作品》词库", "meta": {"official_videos": [
        {"title": "官方预告", "youtube_id": "a1B2c3D4e5F", "source_url": "https://example.org/film"}]}}
    decks = [dict(anime, id="other", name="无视频", meta={}), dict(anime, id="en-scene-clips", lang="en",
             category="drama", name="电影词库", meta={}), dict(anime, id="ja-scene-clips", category="real_life",
             name="实拍词库", meta={}), official, local]
    words = [{"id": i, "text": word, "lang": "ja", "meaning_zh": word, "examples": [{"id": i, "sentence": word,
              "translation_zh": word, "lang": "ja", "source_type": "anime", "source_title": f"片段 {i}",
              "source_meta": {}, "video_url": f"/fixture-{i}.mp4"}], "deck_ids": [local["id"]],
              "review_state": {"state": 0, "stability": 0}} for i, word in enumerate(["一", "二"], start=1)]
    standard = {
        "/api/auth/me": {"id": 1, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0},
        "/api/health": {"llm_configured": False}, "/api/decks": decks, "/api/tts/voices": {"en": [], "ja": []},
        "/api/decks/daily-scene": None, "/api/nlp/analyze": {"tokens": []}, "/api/words/1/related": [], "/api/words/2/related": [],
    }
    requests = []

    def serve(route):
        url = urlsplit(route.request.url)
        if url.path == "/api/words":
            selected = parse_qs(url.query).get("deck_id", [""])[0]
            requests.append(selected)
            items = words if selected == local["id"] else []
            route.fulfill(json={"items": items, "total": len(items)})
        else:
            route.fulfill(json=standard[url.path])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.route("**/api/**", serve)
        page.goto(base + "/#vocab")
        banner = page.locator(".vocab-banner")
        expect(banner.get_by_role("heading", name="看动漫学日语")).to_be_visible()
        works = banner.get_by_role("group", name="动漫作品")
        expect(works.get_by_role("button")).to_have_count(2)
        assert "こうしす" in banner.get_by_role("button").first.inner_text()
        cover = works.get_by_role("button", name="こうしす", exact=False)
        expect(cover.locator("img")).to_be_visible()
        assert cover.locator("img").evaluate("image => image.complete && image.naturalWidth > 0")
        credit = banner.locator("details")
        credit.locator("summary").click()
        expect(credit).to_contain_text("2019 OPAP-JP")
        assert credit.get_by_role("link", name="逐集署名").get_attribute("href") == "https://opap.jp/contributors/kosys_ep03.html"
        assert credit.get_by_role("link", name="CC BY 4.0").get_attribute("href") == "https://creativecommons.org/licenses/by/4.0/"
        credit.locator("summary").click()
        expect(banner.get_by_role("button", name="英语电影原声")).to_be_visible()
        expect(banner.get_by_role("button", name="日语实拍场景")).to_be_visible()
        works.get_by_role("button", name="漫画作品", exact=False).click()
        player = page.get_by_role("region", name="作品官方视频")
        expect(player.get_by_role("button", name="播放官方预告")).to_be_in_viewport()
        works.get_by_role("button", name="こうしす", exact=False).click()
        video = page.locator(".example-card video")
        expect(video).to_be_in_viewport()
        if width == 390:
            back = page.get_by_role("button", name="返回词汇列表")
            expect(back).to_be_in_viewport()
            back.click()
            expect(page.locator(".word-row.selected")).to_be_focused()
        page.locator(".word-row").filter(has_text="二").click()
        expect(video).to_have_attribute("src", "/fixture-2.mp4")
        page.reload()
        resume = page.locator(".vocab-banner").get_by_role("button", name="こうしす", exact=False)
        expect(resume).to_contain_text("继续学习")
        resume.click()
        expect(video).to_have_attribute("src", "/fixture-2.mp4")
        expect(video).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert local["id"] in requests and official["id"] in requests

        standard["/api/decks"] = [*decks[:3], official]
        page.reload()
        expect(banner.get_by_role("heading", name="看动漫学日语")).to_be_visible()
        expect(banner.get_by_role("button", name="漫画作品", exact=False)).to_be_visible()
        expect(banner.locator("img")).to_have_count(0)

        standard["/api/decks"] = decks[:3]
        page.reload()
        expect(banner.get_by_role("heading", name="看动漫学日语")).to_have_count(0)
        expect(banner.locator("img")).to_have_count(0)
        expect(banner.get_by_role("button", name="英语电影原声")).to_be_visible()
        browser.close()


def test_first_mobile_sign_in_shows_the_banner_without_page_overflow():
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    decks = [{"id": category, "name": category, "lang": "ja", "category": category, "is_public": True,
              "word_count": 1, "meta": {}} for category in ["basic", "anime", "drama", "real_life", "custom"]]
    decks[1].update(id="anime-kosys", name="《こうしす！》", meta={"has_local_video": True})
    user = {"id": 1, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0}
    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/auth/me":
            return route.fulfill(status=401, json={})
        route.fulfill(json={"/api/auth/login": user, "/api/health": {"llm_configured": False}, "/api/decks": decks,
                            "/api/decks/guest-samples": [], "/api/decks/daily-scene": None,
                            "/api/tts/voices": {"en": [], "ja": []}, "/api/words": {"items": [], "total": 0}}[path])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 390, "height": 820})
        page.route("**/api/**", api)
        page.goto(base + "/#vocab")
        page.locator("#auth-phone").fill("18217778928")
        page.locator("input[type=password]").fill("local-test-password")
        page.get_by_role("button", name="登录 Kotobit").click()
        expect(page.get_by_role("heading", name="看动漫学日语")).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_featured_cover_uses_the_attributed_frame_from_the_shipped_pack():
    root = Path(__file__).resolve().parents[2]
    frame = "media/kosys-32-62138.webp"
    with ZipFile(root / "packs/anime-kosys.zip") as archive:
        assert (root / "frontend/src/assets/anime-covers/kosys-cab.webp").read_bytes() == archive.read(frame)
        pack = json.loads(archive.read("pack.json"))
    meta = next(e["source_meta"] for w in pack["words"] for e in w.get("examples", []) if e["media"]["image"] == frame)
    assert "2019 OPAP-JP contributors" in meta["attribution"]
    assert meta["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert meta["source_url"] == "https://www.youtube.com/watch?v=FzuYg6e4naE"
