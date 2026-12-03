from urllib.parse import parse_qs, urlsplit

import pytest

from test_workbench_browser import URL, browser, expect


@pytest.fixture
def catalog(browser):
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
            "/api/decks":[dict(deck,id="anime-kosys",name="《こうしす！》"),deck, dict(deck, id="private-films", is_public=False, name="个人片库"),
                           *[dict(deck,id=f"show-{i}",name=f"《同作片段 {i}》") for i in range(6)]],
            "/api/decks/daily-scene":None,"/api/words":{"items":words,"total":2,"offset":0,"limit":20},
            "/api/tts/voices":{},"/api/nlp/analyze":{"tokens":[]},"/api/words/1/related":[],"/api/words/2/related":[],
            "/api/decks/anime-show/scenes":{"items":[{"example":example,"words":terms}],"total":1,"limit":12,"offset":0},
            "/api/decks/anime-show/word-position":{"word_id":2,"position":1}}
    media=[]
    def api(route):
        url = urlsplit(route.request.url)
        params = parse_qs(url.query)
        if url.path.endswith("/scenes") and params.get("q") == ["駅"]:
            offset = int(params.get("offset", ["0"])[0])
            items = [{"example":dict(example, id=100+i, sentence=f"駅の台詞 {i+1}。"), "words":terms}
                     for i in range(offset, min(offset+12, 15))]
            route.fulfill(json={"items":items, "total":15, "limit":12, "offset":offset})
        else:
            route.fulfill(json=routes.get(url.path.replace("/private-films/", "/anime-show/"), {}))

    try:
        page.route("**/api/**", api)
        page.on("request",lambda r:media.append(r.url) if "/media/clips/" in r.url else None)
        yield page, media
    finally:
        page.close()


def test_scene_shelf_loads_one_preview_and_links_each_word_back_to_its_example(catalog):
    page, media = catalog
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


def test_back_from_word_restores_filtered_page_clip_and_link_focus(catalog):
    page, _ = catalog
    page.goto(URL + "/#vocab?deck=anime-show&view=scenes")
    shelf = page.get_by_role("region", name="本作片段索引")
    search = shelf.get_by_role("textbox", name="搜索本作片段")
    search.fill("駅")
    shelf.get_by_role("button", name="下一页片段").click()
    selected = shelf.get_by_role("button", name="打开片段：駅の台詞 14。")
    selected.click()
    word = shelf.get_by_role("link", name="来る", exact=True)
    word.click()
    expect(page.locator(".headword-line h2")).to_have_text("来る")
    # Also simulate coming back after refreshing the word card in this tab.
    page.reload()
    expect(page.locator(".headword-line h2")).to_have_text("来る")
    page.go_back()
    expect(search).to_have_value("駅")
    expect(shelf.get_by_text("第 2 / 2 页")).to_be_visible()
    expect(selected).to_have_attribute("aria-pressed", "true")
    expect(word).to_be_focused()
    shelf.get_by_role("button", name="收起播放区").click()
    expect(selected).to_be_focused()
    assert not shelf.locator("video").count()


def test_blind_scene_hides_tile_transcript_until_revealed(catalog):
    page, _ = catalog
    page.goto(URL + "/#vocab?deck=anime-show&view=scenes")
    shelf = page.get_by_role("region", name="本作片段索引")
    tile = shelf.get_by_role("button", name="打开片段：電車が来ます。")
    tile.click()
    shelf.get_by_role("button", name="盲听", exact=True).click()
    expect(shelf.get_by_text("電車が来ます。", exact=True)).to_have_count(0)
    expect(tile).to_have_count(0)
    assert "電車が来ます。" not in shelf.aria_snapshot()
    expect(shelf.get_by_text("同一幕", exact=True)).to_have_count(0)
    shelf.get_by_role("button", name="偷看例句和中文").click()
    expect(shelf.get_by_text("同一幕", exact=True)).to_be_visible()
    expect(tile).to_be_visible()
    expect(shelf.get_by_text("电车来了。", exact=True)).to_be_visible()
    shelf.get_by_role("button", name="重新隐藏").click()
    expect(tile).to_have_count(0)

def test_private_word_can_return_without_a_shareable_word_url(catalog):
    page, _ = catalog
    page.goto(URL + "/#vocab")
    page.get_by_role("button", name="个人片库").click()
    page.get_by_role("button", name="浏览视频片段").click()
    shelf = page.get_by_role("region", name="本作片段索引")
    shelf.get_by_role("button", name="打开片段：電車が来ます。").click()
    word = shelf.get_by_role("button", name="来る", exact=True)
    word.click()
    expect(page.locator(".headword-line h2")).to_have_text("来る")
    assert "private-films" not in page.url
    page.go_back()
    expect(word).to_be_focused()
    page.go_forward()
    expect(shelf).to_have_count(0)
    expect(page.locator(".headword-line h2")).to_have_text("来る")
    page.go_back()
    expect(word).to_be_focused()
    page.get_by_role("button", name="返回词表").click()
    page.reload()
    expect(page.get_by_role("button", name="浏览视频片段")).to_be_visible()
    expect(shelf).to_have_count(0)


def test_blind_browsing_before_selecting_a_scene(catalog):
    page, _ = catalog
    page.goto(URL + "/#vocab?deck=anime-show&view=scenes")
    shelf = page.get_by_role("region", name="本作片段索引")
    shelf.get_by_role("button", name="盲听选片").click()
    tile = shelf.get_by_role("button", name="打开片段 1", exact=True)
    expect(tile).to_be_visible()
    tile.click()
    expect(shelf.get_by_role("button", name="盲听", exact=True)).to_have_attribute("aria-pressed", "true")
    assert "電車が来ます。" not in shelf.aria_snapshot()
