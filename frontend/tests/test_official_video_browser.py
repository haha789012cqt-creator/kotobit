"""Run with pytest, Playwright, Chrome and a local Vite server."""
import os
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.mark.parametrize("width", [390, 1280])
def test_official_trailer_cues_follow_the_selected_word_and_start_on_demand(width):
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    deck = {"id": "fixture-trailer", "name": "测试作品", "is_public": True, "lang": "ja", "category": "anime",
            "word_count": 2, "meta": {"official_videos": [
                {"title": "测试预告", "youtube_id": "a1B2c3D4e5F", "source_url": "https://example.org/film",
                 "cues": [{"word": "甲", "start": 3, "end": 7, "kind": "spoken"},
                          {"word": "甲", "start": 10, "end": 12, "kind": "onscreen"},
                          {"word": "甲", "start": 16, "end": 18}]}
            ]}}
    words = [{"id": i, "lang": "ja", "text": text, "meaning_zh": text, "examples": [], "deck_ids": [deck["id"]],
              "review_state": {"state": 0, "stability": 0}} for i, text in enumerate(["甲", "甲板"], start=1)]
    responses = {
        "/api/auth/me": {"id": 1, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0},
        "/api/health": {"llm_configured": False}, "/api/decks": [deck], "/api/tts/voices": {"en": [], "ja": []},
        "/api/words": {"items": words, "total": len(words)}, "/api/words/1/related": [], "/api/words/2/related": [],
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": width, "height": 800})
        page.route("**/api/**", lambda route: route.fulfill(json=responses[urlsplit(route.request.url).path]))
        external = []

        def handle_embed(route):
            external.append(route.request.url)
            route.fulfill(body="Local test player", content_type="text/html")

        page.route("https://www.youtube-nocookie.com/**", handle_embed)
        page.goto(base + "/#vocab")
        page.locator(".deck-tabs").get_by_role("button", name="测试作品", exact=False).click()
        panel = page.get_by_role("region", name="作品官方视频")
        expect(panel.get_by_role("button", name="播放测试预告")).to_be_visible()
        spoken = panel.get_by_role("button", name="听到「甲」", exact=False)
        screen = panel.get_by_role("button", name="画面文字「甲」", exact=False)
        neutral = panel.get_by_role("button", name="原片定位「甲」", exact=False)
        expect(spoken).to_be_visible()
        expect(screen).to_be_visible()
        expect(neutral).to_be_visible()
        expect(panel.locator("iframe")).to_have_count(0)
        assert external == []
        spoken.click()
        frame = panel.locator("iframe")
        expect(frame).to_have_attribute("title", "测试作品 · 测试预告")

        def interval():
            qs = parse_qs(urlsplit(frame.get_attribute("src")).query)
            return qs.get("start"), qs.get("end")

        assert interval() == (["3"], ["7"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert panel.locator('a[href*="t=3s"]').count() == 1
        screen.click()
        assert interval() == (["10"], ["12"])
        page.locator(".word-row").filter(has_text="甲板").click()
        expect(frame).to_have_count(0)
        expect(spoken).to_have_count(0)
        expect(screen).to_have_count(0)
        panel.get_by_role("button", name="播放测试预告").click()
        assert interval() == (None, None)
        browser.close()


def test_verified_word_shortcut_moves_to_page_four_without_searching_or_fetching_intermediate_pages():
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    deck = {"id": "index-anime", "lang": "ja", "name": "测试索引", "category": "anime", "is_public": True,
            "word_count": 74, "meta": {"official_videos": [{"title": "测试预告", "youtube_id": "a1B2c3D4e5F",
            "source_url": "https://example.org/film", "cues": [{"word": "遠い", "start": 20, "end": 22, "kind": "spoken"}]}]}}
    tracked = []
    requests = []

    def data(route):
        url = urlsplit(route.request.url)
        params = parse_qs(url.query)
        if url.path == "/api/words":
            offset = int(params.get("offset", [0])[0])
            if params.get("deck_id") == [deck["id"]]:
                tracked.append(offset)
            items = [{"id": i + 1, "text": "遠い" if i == 73 else f"単語{i}", "lang": "ja", "examples": [],
                      "meaning_zh": "远" if i == 73 else "单词", "deck_ids": [deck["id"]],
                      "review_state": {"state": 0, "stability": 0}} for i in range(offset, min(offset + 24, 74))]
            route.fulfill(json={"items": items, "total": 74, "offset": offset, "limit": 24})
        elif url.path.endswith("/word-position"):
            requests.append((url.path, params))
            route.fulfill(json={"word_id": 74, "position": 73})
        elif url.path.endswith("/related"):
            route.fulfill(json=[])
        else:
            route.fulfill(json={"/api/decks": [deck], "/api/tts/voices": {"en": [], "ja": []},
                "/api/auth/me": {"id": 1, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0},
                "/api/health": {"llm_configured": False}}[url.path])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 390, "height": 800})
        page.route("**/api/**", data)
        page.goto(base + "/#vocab")
        page.locator(".vocab-banner").get_by_role("button", name="测试索引", exact=False).click()
        panel = page.get_by_role("region", name="作品官方视频")
        shortcut = panel.get_by_role("group", name="预告片中的词").get_by_role("button", name="遠い", exact=True)
        expect(shortcut).to_be_visible()
        expect(panel.get_by_role("button", name="听到「遠い」", exact=False)).to_have_count(0)
        shortcut.click()
        expect(panel.get_by_role("button", name="听到「遠い」", exact=False)).to_be_visible()
        expect(page.locator(".detail-stage .headword-line h2")).to_have_text("遠い")
        expect(page.get_by_role("textbox", name="搜索词汇")).to_have_value("")
        assert requests == [("/api/decks/index-anime/word-position", {"text": ["遠い"], "lang": ["ja"]})]
        assert 72 in tracked and 24 not in tracked and 48 not in tracked
        page.reload()
        expect(page.locator(".word-row.selected")).to_contain_text("遠い")
        expect(page.locator(".word-list .pagination")).to_contain_text("第 4 页")
        browser.close()
