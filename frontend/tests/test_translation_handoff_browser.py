import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


@pytest.mark.parametrize(("public", "whole_quote", "with_recording"), [
    (True, False, False), (False, False, False), (True, True, False), (True, False, True),
])
def test_example_enters_translation_with_context_and_waits_for_submit(browser, public, whole_quote, with_recording):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3000)
    sentence = "少々お待ちください。"
    source = "职场对话 · 接听电话"
    example = {"id": 1, "lang": "ja", "source_type": "anime", "source_title": source, "source_meta": {},
               "sentence": sentence, "translation_zh": "请稍等。"}
    headword = "少々"
    played = []
    if with_recording:
        with ZipFile(Path(__file__).resolve().parents[2] / "packs/anime-kosys.zip") as pack:
            term = json.loads(pack.read("pack.json"))["words"][0]
            original = term["examples"][0]
            headword, source, sentence = term["text"], original["source_title"], original["sentence"]
            clip = "/media/clips/anime-kosys/" + original["media"]["audio"]
            mp3 = pack.read(original["media"]["audio"])
            example.update(original, audio_url=clip)

        def serve_mp3(route):
            played.append(route.request.url)
            route.fulfill(body=mp3, content_type="audio/mpeg")
        page.route("**" + clip, serve_mp3)
    word = {"id": 8, "lang": "ja", "text": headword, "reading": "しょうしょう", "meaning_zh": "稍微", "deck_ids": [],
            "examples": [example], "review_state": {"state": 0, "stability": 0}}
    deck = {"id":"study-phone","name":"接听电话","lang":"ja","category":"anime","word_count":1,"is_public":True,"meta":{}}
    word.update(is_public=public,deck_ids=[deck["id"]] if public else [])
    if whole_quote: word["text"] = sentence
    calls = []
    def mock(route):
        path = urlsplit(route.request.url).path
        if path == "/api/ai/translate":
            calls.append(json.loads(route.request.post_data))
        responses = {
            "/api/health": {"llm_configured": True}, "/api/decks": [deck] if public else [], "/api/decks/study-phone/word-position": {"word_id":8,"position":0}, "/api/nlp/analyze": {"tokens": []},
            "/api/words": {"items": [word], "total": 1, "limit": 20, "offset": 0}, "/api/words/8/related": [],
            "/api/auth/me": {"id": 1, "role_id": "user", "permissions": ["vocab.read", "ai.translate"], "daily_ai_quota": 10, "ai_used_today": 0},
            "/api/tts/voices": {"en": [], "ja": []}, "/api/ai/history": {"items": [], "total": 0},
            "/api/ai/translate": {"source_lang": "ja", "target_lang": "zh", "translation": "请您稍等一下。", "vocab": [], "notes": ""},
        }
        route.fulfill(json=responses.get(path, {}))
    try:
        page.route("**/api/**", mock)
        page.goto(URL+"/#vocab")
        page.locator(".word-row").first.click()
        page.get_by_role("button", name="带到翻译工作台").click()
        expect(page.get_by_placeholder("在这里输入或粘贴原文…")).to_have_value(sentence)
        assert source in page.get_by_label("语境",exact=False).first.input_value()
        assert calls == [] and not played and page.url.endswith("#workbench")
        replay = page.get_by_role("button", name="听原句原声", exact=True)
        if with_recording:
            replay.click()
            expect(page.get_by_role("button", name="停止播放")).to_be_visible()
            assert played and not calls
            field = page.get_by_placeholder("在这里输入或粘贴原文…")
            field.fill("次の文章です。")
            expect(page.get_by_role("button", name="停止播放")).to_have_count(0)
            expect(replay).to_have_count(0)
            field.fill(sentence)
            expect(replay).to_be_visible()
        else:
            expect(replay).to_have_count(0)
        storage = page.evaluate("JSON.stringify([localStorage,sessionStorage])")
        assert sentence not in storage and source not in storage
        page.get_by_label("语境",exact=False).first.fill(source + "，面对的是来电客户。")
        page.get_by_role("button", name="开始翻译").click()
        expect(page.get_by_text("请您稍等一下。", exact=True)).to_be_visible()
        assert len(calls) == 1 and calls[0]["text"] == sentence and source in calls[0]["context"]
        assert calls[0]["context"].endswith("来电客户。")
        if with_recording:
            assert clip not in json.dumps(calls) and clip not in storage
            result = page.get_by_role("region", name="原文", exact=True)
            page.get_by_placeholder("在这里输入或粘贴原文…").fill("另起一段")
            expect(replay).to_have_count(0)
            result.get_by_role("button", name="重听原句原声").click()
            expect(result.get_by_role("button", name="停止播放")).to_be_visible()
        label = "返回本作词库" if whole_quote else "返回词卡" if public else "返回词汇列表"
        page.get_by_role("link", name=label).click()
        if whole_quote:
            expect(page.locator(".word-row").first).to_be_visible()
            assert page.url.endswith("#vocab?deck=study-phone")
        elif public:
            expect(page.locator(".detail-stage .headword-line h2")).to_have_text(headword)
            expect(page.get_by_role("button", name="带到翻译工作台")).to_be_visible()
        else:
            expect(page.locator(".word-row").first).to_be_visible()
            assert page.url.endswith("#vocab")
        page.evaluate("location.hash='#workbench'")
        expect(page.get_by_placeholder("在这里输入或粘贴原文…")).to_have_value("")
        assert len(calls) == 1
    finally: page.close()


def test_current_episode_line_uses_only_selected_text_and_returns_to_its_deck(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    deck = {"id":"episode-demo","name":"值班实习","lang":"ja","category":"anime","word_count":1,
            "is_public":True,"meta":{"has_episode_library":True}}
    def line(start, end, text): return {"start_ms":start,"end_ms":end,"sentence":text,
                                        "translation_zh":"测试","words":[]}
    first = "電話を取ります。"
    neighbor = "別の秘密の台詞です。"
    episode = {"id":"first","title":"第1话 · 值班","duration_ms":5660,"video":"fixture.mp4","poster":"poster.webp",
               "captions":"fixture.vtt","cues":[line(0,4600,first),line(4600,5600,neighbor)]}
    calls = []
    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/ai/translate": calls.append(route.request.post_data)
        answers = {"/api/health":{"llm_configured":True},"/api/tts/voices":{},"/api/decks":[deck],
            "/api/auth/me":{"id":1,"role_id":"user","permissions":["vocab.read","ai.translate"]},
            "/api/words":{"items":[],"total":0},"/api/decks/episode-demo/episodes":[episode],"/api/ai/history":{"items":[],"total":0}}
        route.fulfill(json=answers.get(path,{}))
    page.route("**/api/**",api)
    assets=Path(__file__).parents[1]/"src/assets/guest-scenes"
    def media(route):
        path=urlsplit(route.request.url).path
        if path.endswith(".mp4"): route.fulfill(body=(assets/"guest-kosys-phone.mp4").read_bytes(),content_type="video/mp4")
        elif path.endswith(".webp"): route.fulfill(body=(assets/"guest-kosys-phone.webp").read_bytes(),content_type="image/webp")
        else: route.fulfill(body="WEBVTT\n",content_type="text/vtt")
    page.route("**/media/series/**",media)
    try:
        page.goto(URL+"/#vocab?deck=episode-demo")
        panel=page.get_by_role("region",name="整集学习")
        panel.get_by_role("button",name="观看第1话 · 值班").click()
        panel.get_by_label("跳到精选对白").select_option("0")
        panel.get_by_role("button",name="带到翻译工作台").click()
        expect(page.get_by_placeholder("在这里输入或粘贴原文…")).to_have_value(first)
        context = page.get_by_label("语境",exact=False).first.input_value()
        assert "值班实习" in context and "第1话" in context and neighbor not in context and not calls
        page.get_by_role("link",name="返回本作词库").click()
        expect(panel).to_be_visible()
        assert page.url.endswith("#vocab?deck=episode-demo")
    finally:
        page.close()


def test_readonly_user_has_no_action_and_switched_identity_gets_an_empty_workbench(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    owner, allowed = 1, False
    attempts, billed = [], []
    sentence = "只有第一位学习者能看的例句。"
    def api(route):
        path = urlsplit(route.request.url).path
        if path == "/api/ai/translate":
            payload = route.request.post_data_json
            attempts.append(payload["expected_user_id"])
            if payload["expected_user_id"] != owner:
                return route.fulfill(status=409,json={"detail":"Translation account changed"})
            billed.append(owner)
        example={"id":1,"sentence":sentence,"lang":"ja","translation_zh":"测试","source_type":"text","source_meta":{},"source_title":"我的私密笔记"}
        word={"id":8,"text":"名札","reading":"なふだ","meaning_zh":"名牌","lang":"ja","is_public":False,"deck_ids":[],"examples":[example],"review_state":{}}
        answers={"/api/auth/me":{"id":owner,"display_name":f"学员{owner}","role_id":"member",
                    "permissions":["vocab.read"]+(["ai.translate"] if allowed else []),"daily_ai_quota":3,"ai_used_today":0},
                 "/api/health":{"llm_configured":True},"/api/decks":[],"/api/tts/voices":{},"/api/nlp/analyze":{"tokens":[]},
                 "/api/words":{"items":[word],"total":1},"/api/words/8/related":[],"/api/ai/history":{"items":[],"total":0}}
        route.fulfill(json=answers.get(path,{}))
    page.route("**/api/**",api)
    try:
        page.goto(URL+"/#vocab")
        page.locator(".word-row").click()
        expect(page.locator(".example-card")).to_be_visible()
        expect(page.get_by_role("button",name="带到翻译工作台")).to_have_count(0)
        allowed=True
        page.reload()
        page.locator(".word-row").click()
        page.get_by_role("button",name="带到翻译工作台").click()
        source=page.get_by_placeholder("在这里输入或粘贴原文…")
        expect(source).to_have_value(sentence)
        owner=2  # Another tab changed the HTTP session while this form was open.
        page.get_by_role("button",name="开始翻译").click()
        expect(source).to_have_value("")
        expect(page.get_by_label("语境",exact=False).first).to_have_value("")
        expect(page.get_by_role("link",name="返回词汇列表")).to_have_count(0)
        assert attempts == [1] and billed == []
    finally:
        page.close()
