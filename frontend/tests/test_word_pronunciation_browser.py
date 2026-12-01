"""Capture real mobile browser requests; audio responses are short local fixtures."""
import io
import wave
from pathlib import Path
from zipfile import ZipFile
from urllib.parse import urlsplit

import pytest

from test_workbench_browser import URL, browser, expect


@pytest.fixture
def learner(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    page.set_default_timeout(5000)
    example = {"id":9,"word_id":3,"sentence":"人気がある。","translation_zh":"很受欢迎。",
               "lang":"ja","source_type":"anime","source_meta":{},"source_title":"练习","audio_url":"/media/test-original.mp3"}
    word = {"id":3,"text":"人気","reading":"ひとけ","meaning_zh":"人的气息","lang":"ja","examples":[example],
            "deck_ids":[],"review_state":{"state":0,"stability":0},"interval_previews":{},"distractors":[]}
    calls, files = [], []
    def api(route):
        path = urlsplit(route.request.url).path
        data = {"/api/auth/me":{"id":8,"role_id":"user","permissions":["vocab.read","review.use"]},
                "/api/decks":[],"/api/health":{},"/api/tts/voices":{},"/api/words":{"items":[word],"total":1},
                "/api/words/3/related":[],"/api/review/quiz":[word],"/api/review/stats":{},
                "/api/review/plan":{"daily_new_goal":10,"daily_review_goal":10,"today_reviewed":0,"today_new_learned":0,"due_count":0},
                "/api/nlp/analyze":{"tokens":[{"surface":"人気","lemma":"人気","reading":"にんき","is_word":True,"has_kanji":True},
                    {"surface":"がある。","lemma":"","reading":"","is_word":False,"has_kanji":False}]},
                "/api/words/lookup":{"word":{**word,"reading":"にんき"},"in_saved_deck":False,"candidates":[]}}
        if path == "/api/tts":
            calls.append(route.request.post_data_json["text"])
            route.fulfill(json={"audio_url":f"/media/test-speech-{len(calls)}.wav","cached":False,"voice":"local"})
        else: route.fulfill(json=data.get(path,{}))
    pack = Path(__file__).resolve().parents[2] / "packs/en-scene-clips.zip"
    with ZipFile(pack) as archive:
        recorded = archive.read(next(name for name in archive.namelist() if name.endswith(".mp3")))
    def sound(route):
        path = urlsplit(route.request.url).path
        files.append(path)
        if path.endswith(".mp3"): route.fulfill(content_type="audio/mpeg",body=recorded)
        else: route.fulfill(content_type="audio/wav",body=wav.getvalue())
    wav=io.BytesIO()
    with wave.open(wav,"wb") as snd:
        snd.setparams((1,2,8000,0,"NONE","not compressed"));snd.writeframes(bytes(8000*2))
    page.route("**/api/**",api)
    page.route("**/media/test-*",sound)
    yield page,calls,files
    page.close()


def test_word_and_contextual_token_send_different_readings_on_mobile(learner):
    page,calls,files = learner
    page.goto(URL+"/#vocab")
    page.locator(".word-row").filter(has_text="人的气息").click()
    page.get_by_title("朗读词汇").click()
    expect(page.locator(".headword-line").get_by_role("button",name="停止播放")).to_be_visible()
    assert calls == ["ひとけ"]
    page.locator(".headword-line").get_by_role("button",name="停止播放").click()
    page.get_by_role("button",name="朗读并查询 人気").click()
    expect(page.get_by_role("dialog",name="点词查词典")).to_be_visible()
    assert calls == ["ひとけ","にんき"]
    page.get_by_role("button",name="关闭词典").click()
    with page.expect_request(lambda r:r.url.endswith("/media/test-original.mp3")):
        page.get_by_role("button",name="播放例句").click()
    assert calls == ["ひとけ","にんき"]


@pytest.mark.parametrize("mode", ["拼写听写","磨耳朵连播"])
def test_word_pronunciation_in_dictation_and_playlist(learner,mode):
    page,calls,files=learner
    page.goto(URL+"/#review")
    page.locator(".mode-card").filter(has_text=mode).click()
    with page.expect_request(lambda r:r.url.endswith("/media/test-speech-1.wav")):
        page.locator(".launch-btn").click()
    assert calls==["ひとけ"]
    if mode=="拼写听写":
        expect(page.locator(".quiz-type")).not_to_contain_text("ひとけ")
        page.locator(".quiz-type").get_by_role("button",name="停止播放").click()
        page.locator(".quiz-type").get_by_role("button",name="重听发音").click()
        expect(page.locator(".quiz-type").get_by_role("button",name="停止播放")).to_be_visible()
        assert calls==["ひとけ"]
    else:
        page.get_by_role("button",name="暂停连播").click()
        page.get_by_role("button",name="继续连播").click()
        with page.expect_request(lambda r:r.url.endswith("/media/test-original.mp3")): pass
        assert calls==["ひとけ"]
