from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


def test_scene_shelf_loads_one_preview_and_links_each_word_back_to_its_example(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    page.set_default_timeout(3000)
    deck={"id":"anime-show","name":"《测试动画》","lang":"ja","category":"anime","word_count":2,"is_public":True,
          "meta":{"has_local_video":True}}
    example={"id":11,"word_id":1,"lang":"ja","source_type":"anime","source_meta":{"audio_source":"作品日语原声"},
             "source_title":"同一幕","sentence":"電車が来ます。","translation_zh":"电车来了。",
             "video_url":"/media/clips/anime-show/media/train.mp4","image_url":None,"duration_ms":4500}
    terms=[{"word_id":1,"example_id":11,"text":"電車","reading":"でんしゃ"},
           {"word_id":2,"example_id":12,"text":"来る","reading":"くる"}]
    words=[{"id":t["word_id"],"text":t["text"],"reading":t["reading"],"lang":"ja","meaning_zh":"释义",
            "is_public":True,"deck_ids":[deck["id"]],"examples":[dict(example,id=t["example_id"],word_id=t["word_id"])],
            "review_state":{"state":0,"stability":0}} for t in terms]
    routes={"/api/auth/me":{"id":1,"role_id":"user","permissions":["vocab.read"]},"/api/health":{},
            "/api/decks":[dict(deck,id="anime-kosys",name="《こうしす！》"),deck,
                           *[dict(deck,id=f"show-{i}",name=f"《同作片段 {i}》") for i in range(6)]],
            "/api/decks/daily-scene":None,"/api/words":{"items":words,"total":2,"offset":0,"limit":20},
            "/api/tts/voices":{},"/api/nlp/analyze":{"tokens":[]},"/api/words/1/related":[],"/api/words/2/related":[],
            "/api/decks/anime-show/scenes":{"items":[{"example":example,"words":terms}],"total":1,"limit":12,"offset":0},
            "/api/decks/anime-show/word-position":{"word_id":2,"position":1}}
    media=[]
    try:
        page.route("**/api/**",lambda r:r.fulfill(json=routes.get(urlsplit(r.request.url).path,{})))
        page.on("request",lambda r:media.append(r.url) if "/media/clips/" in r.url else None)
        page.goto(URL+"/#vocab?deck=anime-show&view=scenes")
        shelf=page.get_by_role("region",name="本作片段索引")
        expect(shelf).to_be_visible()
        expect(shelf).to_be_focused()
        expect(shelf.get_by_role("heading", name="本作片段", exact=False)).to_be_in_viewport()
        assert shelf.locator("h2").bounding_box()["y"] >= page.locator(".topbar").bounding_box()["height"] - 1
        assert shelf.locator("video").count()==0 and media==[]
        shelf.get_by_role("button",name="打开片段：電車が来ます。").click()
        expect(shelf.locator("video")).to_have_attribute("preload","none")
        shelf.locator("video").evaluate("v => { window.closedClip = v }")
        shelf.get_by_role("link",name="来る",exact=True).click()
        expect(page.locator(".headword-line h2")).to_have_text("来る")
        assert "example=12" in page.url
        expect(shelf).to_have_count(0)
        assert page.evaluate("window.closedClip.getAttribute('src')") is None
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally: page.close()
