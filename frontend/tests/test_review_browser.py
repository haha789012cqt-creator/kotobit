"""Run against a local Vite server with pytest, Playwright and Chrome."""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


URL = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
FIXTURE = """
const word = {id: 40, text: 'beacon', meaning_zh: '灯塔', lang: 'en', examples: [], deck_ids: [],
  review_state: {state: 0, stability: 0}, interval_previews: {1:'10m',2:'15m',3:'3d',4:'16d'},
  distractors: ['砖','云','书'].map((meaning_zh,i) => ({word_id:i+1, text:'word'+i, meaning_zh}))}
window.submissions = []
window.committed = new Set()
const original = window.fetch
window.fetch = async (input, options) => {
  const url = new URL(input, location.href)
  if (!url.pathname.startsWith('/api/')) return original(input, options)
  const respond = data => Response.json(data)
  switch (url.pathname) {
    case '/api/auth/me': return respond({id:1, role_id:'user', permissions:['review.use'], daily_ai_quota:0})
    case '/api/health': return respond({llm_configured:false})
    case '/api/review/plan': return respond({daily_new_goal:1,daily_review_goal:5,today_reviewed:0,today_new_learned:0,due_count:0})
    case '/api/review/stats': return respond({today_reviewed:0,due_count:0,mastered_count:0,streak:0})
    case '/api/review/quiz': return respond([{...word, examples:window.reviewExamples ?? []}])
    case '/api/nlp/analyze': return respond({tokens: []})
    case '/api/tts':
      if (window.spoken) window.spoken.push(JSON.parse(options.body).text)
      return Response.json({detail:'Offline'}, {status:403})
    case '/api/review/submit': {
      const data = JSON.parse(options.body)
      window.submissions.push(data)
      if (!window.healthy && window.submissions.length === 1) {
        if (window.commitFirst) window.committed.add(data.request_id)
        await new Promise(resolve => { window.release = resolve })
        throw new TypeError('Network connection lost')
      }
      window.committed.add(data.request_id)
      return respond({})
    }
    default: throw Error('Unexpected request ' + url.pathname)
  }
}
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome")
        yield chrome
        chrome.close()


@pytest.mark.parametrize(("mode", "commit_first"), [
    ("听音选义", True), ("拼写听写", False), ("极简闪卡", True),
])
def test_review_retries_the_original_answer_and_counts_it_once(browser, mode, commit_first):
    page = browser.new_page()
    page.set_default_timeout(3000)
    try:
        page.add_init_script(FIXTURE)
        page.goto(URL + "/#review")
        page.evaluate("(value) => { window.commitFirst = value }", commit_first)
        page.locator(".mode-card").filter(has_text=mode).click()
        page.locator(".launch-btn").click()
        stage = page.locator(".practice-shell")
        if mode == "极简闪卡":
            expect(stage.get_by_role("button", name="翻看答案")).to_be_visible()
            page.keyboard.press("Space")
            expect(stage.locator(".rating").first).to_be_enabled()
            page.keyboard.press("1")
        elif mode == "拼写听写":
            stage.locator(".type-input").fill("wrong")
            stage.get_by_role("button", name="确认答案").click()
        else:
            stage.locator(".choice-btn").filter(has_text="灯塔").click()

        page.wait_for_function("typeof window.release === 'function'")
        advance = stage.locator(".practice-next-row button")
        if mode == "极简闪卡":
            expect(stage.locator(".rating").first).to_be_disabled()
        else:
            expect(advance).to_be_disabled()
        page.keyboard.press("Enter")
        page.keyboard.press("Space")
        page.keyboard.press("k")
        page.evaluate("window.release()")
        retry = stage.get_by_role("button", name="重试", exact=True)
        expect(retry).to_be_visible()
        assert page.evaluate("window.submissions.length") == 1
        if mode == "极简闪卡":
            page.keyboard.press("4")
        else:
            page.keyboard.press("Enter")
            expect(advance).to_be_disabled()
        assert page.evaluate("window.submissions.length") == 1

        retry.click()
        page.wait_for_function("window.submissions.length === 2")
        first, second = page.evaluate("window.submissions")
        assert first == second and first.get("request_id")
        assert page.evaluate("window.committed.size") == 1

        if mode == "极简闪卡":
            expect(stage.locator(".hud-badges")).to_contain_text("错题回炉")
            expect(stage.get_by_role("button", name="翻看答案")).to_be_visible()
            page.keyboard.press("Space")
            expect(stage.locator(".rating").first).to_be_enabled()
            page.keyboard.press("3")
            page.wait_for_function("window.submissions.length === 3")
            assert page.evaluate("window.committed.size") == 2
        elif mode == "拼写听写":
            advance.click()
            expect(stage.locator(".hud-badges")).to_contain_text("错题回炉")
            stage.locator(".choice-btn").filter(has_text="灯塔").click()
            advance.click()
            assert page.evaluate("window.submissions.length") == 2
        else:
            expect(advance).to_be_enabled()
            page.keyboard.press("Enter")
        expect(stage.get_by_role("heading", name="太棒了！本轮 1 词训练完成")).to_be_visible()
        summary = stage.locator(".celebration-metrics strong").all_text_contents()
        assert summary == (["100%", "1", "0"] if mode == "听音选义" else ["0%", "1", "1"])
    finally:
        page.close()

def test_first_pass_saves_once_and_space_advances(browser):
    page = browser.new_page()
    try:
        page.add_init_script(FIXTURE)
        page.goto(URL + "/#review")
        page.evaluate("window.healthy = true")
        page.locator(".mode-card").filter(has_text="听音选义").click()
        page.locator(".launch-btn").click()
        stage = page.locator(".practice-shell")
        choice = stage.locator(".choice-btn").filter(has_text="灯塔")
        expect(choice).to_be_visible()
        page.keyboard.press(choice.locator("kbd").inner_text())
        expect(stage.locator(".practice-next-row button")).to_be_enabled()
        page.keyboard.press("Space")
        expect(stage.locator(".celebration-metrics")).to_contain_text("100%")
        assert page.evaluate("window.submissions.length === 1 && window.committed.size === 1")
    finally:
        page.close()


FILM_URL = "/media/clips/en-scene-clips/media/watch-out.mp3"
ORIGINAL_LINE = "The beacon lights our way."
FILM_CREDIT = "Tears of Steel · Blender Foundation"


@pytest.fixture
def film_page(browser):
    import io
    import wave

    page = browser.new_page()
    page.set_default_timeout(3500)
    page.add_init_script(FIXTURE)
    # A short PCM recording exercises natural ended events and interrupted playback in Chrome.
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(bytes(8000))
    page.route("**" + FILM_URL, lambda route: route.fulfill(content_type="audio/wav", body=buf.getvalue()))
    page.goto(URL + "/#review")
    page.evaluate("""examples => {
      window.reviewExamples = examples; window.healthy = true; window.spoken = []; window.recordings = [];
      window.Audio = class extends Audio {
        constructor(url) { super(url); window.recordings.push(this); }
      }
    }""", [
        {"id": 5, "lang":"en", "sentence":"A beacon marks the shore.", "translation_zh":"灯塔标记海岸。",
         "source_type":"real_life", "source_title":"词典例句", "source_meta":{}, "audio_url":None},
        {"id": 9, "lang":"en", "sentence":ORIGINAL_LINE, "translation_zh":"灯塔照亮前路。", "source_type":"drama",
         "source_title":FILM_CREDIT, "source_meta":{"source_url":"https://mango.blender.org/sharing/"}, "audio_url":FILM_URL},
    ])
    try:
        yield page
    finally:
        page.close()


@pytest.mark.parametrize("mode", ["听音选义", "拼写听写"])
def test_review_plays_original_context_without_revealing_or_replacing_headword(film_page, mode):
    page = film_page
    page.locator(".mode-card").filter(has_text=mode).click()
    page.locator(".launch-btn").click()
    stage = page.locator(".practice-shell")
    page.wait_for_function("window.spoken.includes('beacon')")
    stage.get_by_role("button", name="听电影原声例句").click()
    page.wait_for_function("window.recordings.some(a => !a.paused)")
    assert page.evaluate("window.recordings[0].getAttribute('src')") == FILM_URL
    expect(stage.get_by_text(ORIGINAL_LINE, exact=True)).to_have_count(0)
    expect(stage.get_by_text(FILM_CREDIT, exact=True)).to_have_count(0)
    if mode == "拼写听写":
        stage.locator(".type-input").fill("beacon")
        stage.get_by_role("button", name="确认答案").click()
    else:
        stage.locator(".choice-btn").filter(has_text="灯塔").click()
    after = stage.locator(".compact-example")
    expect(after).to_contain_text(ORIGINAL_LINE)
    expect(after).to_contain_text(FILM_CREDIT)
    assert all(text == "beacon" for text in page.evaluate("window.spoken"))


def test_one_word_playlist_loops_original_context_and_stops_on_exit(film_page):
    page = film_page
    page.locator(".mode-card").filter(has_text="磨耳朵连播").click()
    page.locator(".launch-btn").click()
    example = page.locator(".playlist-example")
    expect(example).to_contain_text(ORIGINAL_LINE)
    expect(example).to_contain_text(FILM_CREDIT)
    page.wait_for_function("window.recordings.length >= 2 && !window.recordings[1].paused", timeout=8500)
    assert page.evaluate("window.spoken") == ["beacon", "beacon"]
    page.get_by_role("button", name="返回模式选择").click()
    expect(page.locator(".playlist-card")).to_have_count(0)
    assert page.evaluate("window.recordings.every(a => a.paused)")
