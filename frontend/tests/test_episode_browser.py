"""Full-episode playback consumes media only after the reader opens it."""
from pathlib import Path

import pytest
from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


@pytest.mark.parametrize(("style", "field"), [(None, "跳到精选对白"), ("narration", "跳到精选旁白")])
def test_episode_seek_subtitles_word_and_resume(browser, style, field):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3500)
    deck = {"id": "anime-show", "name": "测试动画", "lang": "ja", "category": "anime", "word_count": 1,
            "is_public": True, "meta": {"has_local_video": True, "has_episode_library": True}}
    term = {"id": 1, "text": "電話", "meaning_zh": "电话", "lang": "ja", "deck_ids": [deck["id"]],
            "is_public": True, "examples": [], "review_state": {"state": 0, "stability": 0}}
    episode = {"id": "sample", "title": "第 1 话", "video": "sample.mp4", "poster": "sample.jpg",
               "captions": "sample.vtt", "duration_ms": 5660, "source_url": "https://example.org/show",
               "credits_url": "https://example.org/credits", "license_url": "https://creativecommons.org/licenses/by/4.0/",
               "attribution": "Film credits", "cues": [{"start_ms": 2100, "end_ms": 3400, "sentence": "お電話です。",
                       "translation_zh": "您的电话。", "words": ["電話"]}]}
    if style: episode["cue_style"] = style
    api = {"/api/decks": [deck], "/api/auth/me": {"id": 1, "role_id": "user", "permissions": ["vocab.read"]},
           "/api/health": {}, "/api/tts/voices": {}, "/api/nlp/analyze": {"tokens": []},
           "/api/decks/anime-show/episodes": [episode], "/api/words/1/related": [],
           "/api/words": {"items": [term], "total": 1, "offset": 0, "limit": 20}}
    media_requests = []
    def route_media(route):
        path = urlsplit(route.request.url).path
        if path.endswith(".mp4"):
            media_requests.append(path)
            file = Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4"
            body = file.read_bytes()
            byte_range = route.request.headers.get("range")
            headers = {"Accept-Ranges": "bytes"}
            if byte_range:
                start, end = byte_range.removeprefix("bytes=").split("-", 1)
                first, last = int(start), int(end) if end else len(body) - 1
                headers["Content-Range"] = f"bytes {first}-{last}/{len(body)}"
                route.fulfill(status=206, headers=headers, body=body[first:last+1], content_type="video/mp4")
            else:
                route.fulfill(headers=headers, body=body, content_type="video/mp4")
        elif path.endswith(".vtt"):
            route.fulfill(body="WEBVTT\n", content_type="text/vtt")
        else:
            route.fulfill(status=404)
    try:
        page.route("**/api/**", lambda r: r.fulfill(json=api.get(urlsplit(r.request.url).path, {})))
        page.route("**/media/series/**", route_media)
        page.goto(URL + "/#vocab?deck=anime-show")
        panel = page.get_by_role("region", name="整集学习")
        expect(panel).to_be_visible()
        assert media_requests == []
        panel.get_by_role("button", name="观看第 1 话").click()
        player = panel.locator("video")
        expect(player).to_be_visible()
        panel.get_by_label(field).select_option("0")
        page.wait_for_function("document.querySelector('.episode-study video').currentTime >= 2")
        expect(panel.get_by_text("您的电话。", exact=True)).to_be_visible()
        expect(panel.get_by_role("link", name="電話", exact=True)).to_have_attribute("href", "#vocab?deck=anime-show&word=%E9%9B%BB%E8%A9%B1")
        player.evaluate("v => v.pause()")
        saved = player.evaluate("v => v.currentTime")
        player.evaluate("v => { window.closedEpisode = v }")
        panel.get_by_role("button", name="收起整集").click()
        expect(panel.locator("video")).to_have_count(0)
        assert page.evaluate("window.closedEpisode.getAttribute('src')") is None
        page.evaluate("document.addEventListener('play', e => e.target.pause(), {capture:true,once:true})")
        panel.get_by_role("button", name="观看第 1 话").click()
        page.wait_for_function("document.querySelector('.episode-study video').readyState >= 1")
        page.wait_for_function("target => Math.abs(document.querySelector('.episode-study video').currentTime - target) < 0.5", arg=saved, timeout=2500)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


def test_switching_works_keeps_only_the_current_interactive_episode_directory(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    decks = [{"id": key, "name": title, "lang": "ja", "category": "anime", "word_count": 1, "is_public": True,
              "meta": {"has_local_video": True, "has_episode_library": True}} for key, title in
             [("first-show", "第一部作品"), ("next-show", "第二部作品")]]
    def serve(route):
        path = urlsplit(route.request.url).path
        if path.endswith("/episodes"):
            title = "第一集甲" if "first-show" in path else "第一集乙"
            return route.fulfill(json=[{"id": "one", "title": title, "video":"sample.mp4", "poster":"sample.jpg",
                                        "captions": "sample.vtt", "duration_ms": 3000, "cues": []}])
        data = {"/api/auth/me": {"id": 3, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0},
                "/api/health": {"llm_configured": False}, "/api/tts/voices": {"en": [], "ja": []},
                "/api/decks": decks, "/api/decks/daily-scene": None, "/api/words": {"items": [], "total": 0}}
        route.fulfill(json=data[path])

    try:
        page.route("**/api/**", serve)
        page.goto(URL + "/#vocab")
        works = page.get_by_role("group", name="动漫作品")
        panel = page.get_by_role("region", name="整集学习", exact=True)
        works.get_by_role("button", name="第一部作品", exact=False).click()
        expect(panel.get_by_role("button", name="观看第一集甲")).to_be_visible()
        works.get_by_role("button", name="第二部作品", exact=False).click()
        expect(page.get_by_role("button", name="观看第一集乙")).to_be_visible()
        expect(panel).to_have_count(1)
        expect(page.get_by_role("button", name="观看第一集甲")).to_have_count(0)
        panel.get_by_role("button", name="观看第一集乙").click()
        expect(panel.locator("video")).to_have_attribute("src", "/media/series/next-show/sample.mp4")
    finally:
        page.close()
