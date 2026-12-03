import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_workbench_browser import URL, browser, expect


CLIP = Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4"
MEDIA_URL = "/media/series/anime-show/sample.mp4"


@pytest.fixture
def scene(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3000)
    calls, speech = [], []
    lines = [
        {"text": "お電話です。", "translation_zh": "您的电话。", "start_ms": 650, "end_ms": 2000},
        {"text": "少々お待ちください。", "translation_zh": "请稍等。", "start_ms": 2550, "end_ms": 4600},
        {"text": "分かりました。", "translation_zh": "明白了。"},
    ]
    lesson = {
        "id": 1, "user_id": 1, "lang": "ja", "title": "電話", "title_zh": "接听电话", "style": "anime_dialogue",
        "length": "short", "difficulty": "入门", "source_kind": "curated", "source_label": "动画原声",
        "deck_id": "anime-show", "deck_name": "测试动画", "target_words": [], "target_word_ids": [], "is_public": True,
        "last_score": None, "last_total": None, "last_answers": None, "has_episode": True, "question_count": 1,
        "segments": [dict(line, index=i, speaker="员工", voice_gender="female") for i, line in enumerate(lines)],
        "questions": [{"id": "q1", "type": "comprehension", "prompt": "员工请对方做什么？", "segment_index": 1,
                       "target_word": "", "options": ["稍等", "挂断"], "answer_index": 0, "explanation_zh": "请稍等。"}],
        "episode_window": {"episode_id": "sample", "start_ms": 300, "end_ms": 5250},
    }
    episode = {"id": "sample", "title": "第 1 话", "video": "sample.mp4", "poster": "sample.jpg",
               "duration_ms": 5660, "cues": [], "source_url": "https://example.org/film",
               "credits_url": "https://example.org/credits", "license_url": "https://creativecommons.org/licenses/by/4.0/",
               "attribution": "作者"}

    def api(route):
        req = route.request
        url = urlsplit(req.url)
        calls.append(url.path + "?" + url.query)
        if url.path == "/api/tts":
            speech.append(req.post_data_json["text"])
            route.fulfill(json={"audio_url": "/test-spoken-line.mp4"})
            return
        data = {"/api/decks": [], "/api/auth/me": {"id": 4, "role_id": "user", "permissions": ["vocab.read"]},
                "/api/health": {}, "/api/tts/voices": {}, "/api/nlp/analyze": {"tokens": []},
                "/api/reading": {"items": [lesson], "total": 1}, "/api/reading/1": lesson,
                "/api/reading/1/submit": {"passage_id": 1, "score": 1, "total": 1, "results": [
                    {"question_id": "q1", "chosen_index": 0, "correct_index": 0, "is_correct": True,
                     "explanation_zh": "请稍等。"}]},
                "/api/decks/anime-show/episodes": [episode]}
        route.fulfill(json=data.get(url.path, {}))

    page.route("**/api/**", api)
    # Let Vite serve native byte ranges so Chrome can seek within the real MP4.
    page.route("**" + MEDIA_URL + "*", lambda route: route.continue_(url=URL + "/src/assets/guest-scenes/" + CLIP.name))
    page.route("**/test-spoken-line.mp4", lambda route: route.fulfill(path=CLIP, content_type="video/mp4"))
    try:
        yield page, calls, speech
    finally:
        page.close()


def enter_lesson(page):
    page.goto(URL + "/#reading?lesson=1")
    panel = page.get_by_role("region", name="原片听力")
    expect(panel).to_be_visible()
    return panel


def wait_for_video(page, playing, low, high):
    page.wait_for_function("""([playing, low, high]) => {
      const v = document.querySelector('.lesson-scene video');
      return v && !v.seeking && !v.paused === playing && v.currentTime >= low && v.currentTime <= high;
    }""", arg=[playing, low, high], timeout=7000)


def test_scene_lesson_uses_original_video_and_stops_at_the_scene_end(scene):
    page, calls, speech = scene
    page.goto(URL + "/#reading")
    page.get_by_role("button", name="动漫原声", exact=True).click()
    page.get_by_text("接听电话", exact=True).click()
    panel = enter_lesson(page)
    page.reload()
    expect(panel).to_be_visible()
    assert any("video_only=true" in url for url in calls)
    assert panel.locator("video").count() == 0
    panel.get_by_role("button", name="播放本幕原声").click()
    wait_for_video(page, True, 0.29, 0.64)
    wait_for_video(page, False, 5.20, 5.55)
    panel.get_by_role("button", name="重播这一幕").click()
    wait_for_video(page, True, 0.29, 0.64)
    assert speech == []


def test_blind_sentence_plays_original_and_stops_at_its_own_end(scene):
    page, _, speech = scene
    enter_lesson(page)
    page.get_by_role("button", name=re.compile(r"第\s*1\s*句")).click()
    wait_for_video(page, True, 0.64, 1.15)
    expect(page.get_by_text("お電話です。", exact=True)).to_have_count(0)
    wait_for_video(page, False, 1.95, 2.24)
    assert speech == []


def test_reveal_transcript_shows_original_and_translation(scene):
    page, _, _ = scene
    enter_lesson(page)
    expect(page.get_by_text("您的电话。", exact=True)).to_have_count(0)
    page.get_by_role("button", name="揭晓原文与译文").click()
    first_line = page.locator(".reading-seg").first
    expect(first_line).to_contain_text("お電話です。")
    expect(first_line.get_by_text("您的电话。", exact=True)).to_be_visible()


def test_second_blind_sentence_wins_before_video_metadata_loads(scene):
    page, _, speech = scene
    panel = enter_lesson(page)
    expect(panel.locator("video")).to_have_count(0)
    first = page.get_by_role("button", name=re.compile(r"第\s*1\s*句"))
    second = page.locator(".blind-seg-pills").get_by_role("button", name=re.compile(r"第\s*2\s*句"))
    first.evaluate("(first, second) => { first.click(); second.click(); }", second.element_handle())
    wait_for_video(page, True, 2.54, 3.1)
    wait_for_video(page, False, 4.55, 4.84)
    assert speech == []


def test_switch_to_quiz_evidence_then_back_to_whole_scene(scene):
    page, _, speech = scene
    panel = enter_lesson(page)
    evidence = page.get_by_role("button", name=re.compile(r"定位.*第\s*2\s*句"))
    expect(evidence).to_have_count(0)
    page.get_by_role("button", name=re.compile("稍等")).click()
    page.get_by_role("button", name=re.compile("提交答卷")).click()
    expect(evidence).to_be_visible()
    page.get_by_role("button", name=re.compile(r"第\s*1\s*句")).click()
    wait_for_video(page, True, 0.64, 1.20)
    evidence.click()
    wait_for_video(page, True, 2.54, 3.1)
    expect(page.locator(".reading-seg.is-evidence")).to_contain_text("#2")
    wait_for_video(page, False, 4.55, 4.84)
    panel.get_by_role("button", name="重播这一幕").click()
    wait_for_video(page, True, 0.29, 0.64)
    previous_player = panel.locator("video").element_handle()
    page.keyboard.press("Escape")
    expect(panel.locator("video")).to_have_count(0)
    assert previous_player.evaluate("v => v.paused && !v.hasAttribute('src')")
    assert speech == []


def test_transcript_replay_untimed_tts_and_release_on_exit(scene):
    page, _, speech = scene
    panel = enter_lesson(page)
    page.get_by_role("button", name="精读对照").click()
    section = page.locator(".reading-seg")
    section.nth(1).get_by_role("button", name="播放第 2 句原声").click()
    wait_for_video(page, True, 2.54, 3.1)
    video = panel.locator("video").element_handle()
    with page.expect_request(lambda req: urlsplit(req.url).path == "/api/tts"):
        section.nth(2).get_by_role("button", name="朗读第 3 句").click()
    assert video.evaluate("v => v.paused")
    assert speech == ["分かりました。"]
    section.nth(0).get_by_role("button", name="播放第 1 句原声").click()
    wait_for_video(page, True, 0.64, 1.25)
    previous_player = panel.locator("video").element_handle()
    page.get_by_role("button", name="返回阅读文库").click()
    expect(panel).to_have_count(0)
    assert previous_player.evaluate("v => v.paused && !v.hasAttribute('src')")


def test_missing_episode_offers_speech_for_a_timed_sentence(scene):
    page, _, speech = scene
    page.route("**/api/decks/anime-show/episodes", lambda route: route.fulfill(json=[]))
    page.goto(URL + "/#reading?lesson=1")
    page.get_by_role("button", name="精读对照").click()
    with page.expect_request(lambda req: urlsplit(req.url).path == "/api/tts"):
        page.get_by_role("button", name="朗读第 1 句").click()
    assert speech == ["お電話です。"]
    expect(page.locator(".lesson-scene video")).to_have_count(0)


def test_nonseekable_movie_falls_back_without_repeated_seeks(scene):
    page, _, speech = scene
    page.route("**" + MEDIA_URL + "*", lambda route: route.fulfill(
        status=200, path=CLIP, content_type="video/mp4", headers={"Accept-Ranges": "none"}))
    panel = enter_lesson(page)
    page.evaluate("""() => {
        window.sceneSeeks = 0;
        document.addEventListener('seeked', event => {
            if (event.target.matches('.lesson-scene video')) window.sceneSeeks++;
        }, true);
    }""")
    page.get_by_role("button", name="精读对照").click()
    page.get_by_role("button", name="播放第 2 句原声").click()
    page.wait_for_function("""() => window.sceneSeeks > 8 || document.querySelector('.lesson-scene [role="alert"]')""")
    assert page.evaluate("window.sceneSeeks") <= 8
    expect(panel.get_by_role("alert")).to_be_visible()
    expect(panel.get_by_role("button", name="重试")).to_be_visible()
    page.wait_for_function("""() => performance.getEntriesByName(location.origin + '/api/tts').length > 0""")
    assert speech == ["少々お待ちください。"]
    assert panel.locator("video").evaluate("video => video.paused")


def test_unplayable_movie_falls_back_once_and_can_retry_when_restored(scene):
    page, _, speech = scene
    panel = enter_lesson(page)
    page.get_by_role("button", name="精读对照").click()
    pattern = "**" + MEDIA_URL + "*"

    def corrupted_video(route):
        route.fulfill(body=b"damaged MP4", content_type="video/mp4")

    page.route(pattern, corrupted_video)
    with page.expect_request(lambda req: urlsplit(req.url).path == "/api/tts"):
        page.get_by_role("button", name="播放第 1 句原声").click()
    expect(panel.get_by_role("alert")).to_be_visible()
    expect(panel.get_by_role("button", name="重试")).to_be_visible()
    with page.expect_request(lambda req: urlsplit(req.url).path == "/api/tts"):
        page.get_by_role("button", name="朗读第 2 句").click()
    page.unroute(pattern, corrupted_video)
    panel.get_by_role("button", name="重试").click()
    wait_for_video(page, True, 0.29, 1.20)
    expect(panel.get_by_role("alert")).to_have_count(0)
    panel.get_by_role("button", name=re.compile(r"播放本幕原声|重播这一幕")).click()
    wait_for_video(page, True, 0.29, 0.64)
    page.get_by_role("button", name="播放第 2 句原声").click()
    wait_for_video(page, True, 2.54, 3.1)
    assert speech == ["お電話です。", "少々お待ちください。"]
