from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


def test_daily_link_opens_the_recommended_scene_first_without_autoplay(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3000)
    daily = {"study_date": "2026-12-01", "expires_in": 3600, "deck_id": "anime-show",
             "deck_name": "《测试动画》", "word": "車内", "example_id": 12, "duration_ms": 3100, "audio_kind": "original"}
    deck = {"id":"anime-show", "name":"《测试动画》", "lang":"ja", "category":"anime",
            "word_count":1, "is_public":True, "meta":{"has_local_video":True}}
    examples = [{"id":n, "word_id":4, "lang":"ja","source_type":"anime","source_meta":{},
                 "source_title":title, "sentence":"車内です。","translation_zh":"在车内。",
                 "video_url":f"/media/clips/{slug}/media/{n}.mp4"}
                for n,slug,title in [(8,"other","另一部"),(10,"anime-show","本作其他片段"),(12,"anime-show","今天的片段")]]
    word = {"id":4,"lang":"ja","text":"車内","reading":"しゃない","meaning_zh":"车内","examples":examples,
            "deck_ids":["anime-show"],"is_public":True,"review_state":{"state":0,"stability":0}}
    responses = {"/api/health":{}, "/api/auth/me":{"id":1,"role_id":"user","permissions":["vocab.read"]},
        "/api/decks":[deck], "/api/decks/daily-scene":daily, "/api/decks/anime-show/word-position":{"word_id":4,"position":0},
        "/api/words":{"items":[word],"limit":20,"offset":0,"total":1}, "/api/nlp/analyze":{"tokens":[]},
        "/api/words/4/related":[], "/api/tts/voices":{}}
    video_requests = []
    try:
        page.route("**/api/**",lambda r:r.fulfill(json=responses.get(urlsplit(r.request.url).path, {})))
        page.on("request",lambda req: video_requests.append(req.url) if urlsplit(req.url).path.startswith("/media/") and ".mp4" in req.url else None)
        page.goto(URL+"/#vocab")
        link=page.get_by_role("link",name="今日一幕：車内")
        expect(link).to_be_visible()
        link.click()
        expect(page.locator(".example-card video").first).to_have_attribute("src", "/media/clips/anime-show/media/12.mp4")
        assert not video_requests
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()
