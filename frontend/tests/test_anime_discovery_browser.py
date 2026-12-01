"""Public catalog discovery, playback entry points and per-user bookmarks in Chrome."""
import os
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.mark.parametrize("width", [390, 1280])
def test_anime_works_come_first_and_resume_the_previous_word(width):
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    anime = {"lang": "ja", "category": "anime", "is_public": True, "word_count": 2}
    local = {**anime, "id": "fixture-animation", "name": "《动画短片》日语词库", "meta": {"has_local_video": True}}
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
        "/api/nlp/analyze": {"tokens": []}, "/api/words/1/related": [], "/api/words/2/related": [],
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
        assert banner.get_by_role("button").all_text_contents()[0].find("漫画作品") >= 0
        expect(banner.get_by_role("button", name="英语电影原声")).to_be_visible()
        expect(banner.get_by_role("button", name="日语实拍场景")).to_be_visible()
        works.get_by_role("button", name="漫画作品", exact=False).click()
        player = page.get_by_role("region", name="作品官方视频")
        expect(player.get_by_role("button", name="播放官方预告")).to_be_in_viewport()
        works.get_by_role("button", name="动画短片", exact=False).click()
        video = page.locator(".example-card video")
        expect(video).to_be_in_viewport()
        if width == 390:
            page.get_by_role("button", name="返回词汇列表").click()
        page.locator(".word-row").filter(has_text="二").click()
        expect(video).to_have_attribute("src", "/fixture-2.mp4")
        page.reload()
        resume = page.locator(".vocab-banner").get_by_role("button", name="动画短片", exact=False)
        expect(resume).to_contain_text("继续学习")
        resume.click()
        expect(video).to_have_attribute("src", "/fixture-2.mp4")
        expect(video).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert local["id"] in requests and official["id"] in requests

        standard["/api/decks"] = decks[:3]
        page.reload()
        expect(banner.get_by_role("heading", name="看动漫学日语")).to_have_count(0)
        expect(banner.get_by_role("button", name="英语电影原声")).to_be_visible()
        browser.close()
