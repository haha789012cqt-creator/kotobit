from pathlib import Path
from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


def test_scene_lesson_uses_original_video_and_stops_at_the_scene_end(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3000)
    calls = []
    lesson = {"id": 1, "user_id": 1, "lang": "ja", "title": "電話", "title_zh": "接听电话", "style": "anime_dialogue",
              "length": "short", "difficulty": "入门", "source_kind": "curated", "source_label": "动画原声",
              "deck_id": "anime-show", "deck_name": "测试动画", "target_words": [], "target_word_ids": [], "is_public": True,
              "last_score": None, "last_total": None, "last_answers": None, "has_episode": True, "question_count": 0,
              "segments": [{"index": 0, "speaker": "员工", "voice_gender": "female", "text": "お電話です。", "translation_zh": "您的电话。"}],
              "questions": [], "episode_window": {"episode_id": "sample", "start_ms": 1250, "end_ms": 2500}}
    episode = {"id": "sample", "title": "第 1 话", "video": "sample.mp4", "poster": "sample.jpg", "duration_ms": 5660,
               "source_url": "https://example.org/film", "credits_url": "https://example.org/credits",
               "license_url": "https://creativecommons.org/licenses/by/4.0/", "attribution": "作者"}
    def api(route):
        url=urlsplit(route.request.url); calls.append(url.path+'?'+url.query)
        data = {"/api/decks": [], "/api/auth/me": {"id": 4, "role_id": "user", "permissions": ["vocab.read"]},
                "/api/health": {}, "/api/tts/voices": {}, "/api/nlp/analyze": {"tokens": []},
                "/api/reading": {"items": [lesson], "total": 1}, "/api/reading/1": lesson,
                "/api/decks/anime-show/episodes": [episode]}
        route.fulfill(json=data.get(url.path, {}))
    try:
        page.route("**/api/**", api)
        page.route("**/media/series/anime-show/sample.mp4*", lambda r: r.fulfill(
            path=Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4", content_type="video/mp4"))
        page.goto(URL+"/#reading")
        page.get_by_role("button", name="动漫原声", exact=True).click()
        expect(page.get_by_text("接听电话", exact=True)).to_be_visible()
        page.get_by_text("接听电话", exact=True).click()
        page.goto(URL + "/#reading?lesson=1")
        page.reload()
        panel=page.get_by_role("region", name="原片听力")
        expect(panel).to_be_visible()
        assert any("video_only=true" in url for url in calls)
        assert panel.locator("video").count()==0
        panel.get_by_role("button", name="播放本幕原声").click()
        page.wait_for_function("v => {const p=document.querySelector('.lesson-scene video');return p && p.currentTime >= 1.25}", arg=None)
        page.wait_for_function("() => {const v=document.querySelector('.lesson-scene video');return v.paused && v.currentTime >= 2.4}", timeout=7000)
        panel.get_by_role("button", name="重播这一幕").click()
        page.wait_for_function("() => {const v=document.querySelector('.lesson-scene video');return !v.paused && v.currentTime < 2.2}")
    finally: page.close()
