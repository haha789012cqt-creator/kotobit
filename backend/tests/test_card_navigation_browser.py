"""Vocab page and word movement should be one continuous, resumable reading flow."""

import os

import pytest
from test_arcade import install
from test_review_resume_browser import url as url

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Needs Chrome and production build"
)


@pytest.mark.parametrize("width", [320, 1280])
def test_flip_cards_cross_page_in_both_directions_and_resume_without_grading(
    client, url, admin_credentials, width
):
    pw = pytest.importorskip("playwright.sync_api")
    words = client.get("/api/words?limit=60").json()["items"]
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.set_default_timeout(3500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab")
        page.locator(".word-row").nth(23).click()
        bar = page.get_by_role("group", name="词卡导航")
        head = page.locator(".headword-card h2")
        pw.expect(head).to_have_text(words[23]["text"])
        bar.get_by_role("button", name="下一个词").click()
        pw.expect(head).to_have_text(words[24]["text"])
        pw.expect(bar).to_contain_text("25 / 48")
        bar.get_by_role("button", name="上一个词").click()
        pw.expect(head).to_have_text(words[23]["text"])
        bar.get_by_role("button", name="下一个词").press("ArrowRight")
        pw.expect(head).to_have_text(words[24]["text"])
        page.get_by_role("button", name="学习记录").first.click()
        page.get_by_role("dialog").get_by_role("textbox").press("ArrowRight")
        page.keyboard.press("Escape")
        pw.expect(head).to_have_text(words[24]["text"])
        if width < 760:
            page.get_by_role("button", name="返回词汇列表").click()
            pw.expect(page.locator(".word-row.selected")).to_be_focused()
        page.reload()
        pw.expect(page.locator(".word-row.selected strong")).to_have_text(words[24]["text"])
        page.locator(".word-row").last.click()
        pw.expect(bar.get_by_role("button", name="下一个词")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0


def test_english_filter_and_compact_shelf_do_not_override_other_accounts(
    client, url, settings, admin_credentials
):
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(3700)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab")
        page.get_by_role("heading", name="看动漫学日语").wait_for()
        page.get_by_role("button", name="英语", exact=True).click()
        page.get_by_role("heading", name="看电影学英语").wait_for()
        panel = page.locator(".vocab-banner")
        pw.expect(panel.get_by_role("link", name="听英语电台")).to_have_attribute(
            "href", "#arcade?mode=radio&lang=en"
        )
        page.get_by_role("button", name="收起推荐").click()
        pw.expect(panel).to_have_count(0)
        page.reload()
        page.get_by_role("button", name="展开推荐").click()
        page.get_by_role("heading", name="看电影学英语").wait_for()
        page.get_by_role("button", name="日语", exact=True).click()
        page.get_by_role("heading", name="看动漫学日语").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_turn_audio_is_opt_in_and_follows_the_real_clip_after_leaving_a_deep_link(
    client, url, settings, admin_credentials
):
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 320, "height": 760})
        page.set_default_timeout(4000)
        requests = []
        page.on("request", lambda req: requests.append(req.url))
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab?deck=en-scene-clips&word=robotics")
        card = page.locator(".headword-card h2")
        pw.expect(card).to_have_text("robotics")
        assert not any(r.endswith(".mp3") for r in requests)
        nav = page.get_by_role("group", name="词卡导航")
        mode = nav.get_by_label("翻词朗读")
        mode.select_option("example")
        pw.expect(page.locator(".example-audio").get_by_role("button", name="停止播放").first).to_be_visible()
        nav.get_by_role("button", name="下一个词").click()
        pw.expect(card).to_have_text("awesome")
        pw.expect(page.locator(".example-audio").get_by_role("button", name="停止播放").first).to_be_visible()
        nav.get_by_role("button", name="下一个词").click()
        pw.expect(card).to_have_text("admit")
        pw.expect(page.locator(".example-audio").get_by_role("button", name="停止播放").first).to_be_visible()
        assert not any(r.endswith("/api/tts") for r in requests)
        mode.select_option("off")
        assert page.locator(".example-audio").get_by_role("button", name="停止播放").count() == 0
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.reload()
        page.locator(".word-row.selected").click()
        pw.expect(mode).to_have_value("off")


def test_swipe_moves_only_for_an_intentional_horizontal_gesture_and_keeps_search_scope(
    client, url, admin_credentials
):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 820}, has_touch=True)
        page.set_default_timeout(4000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab")
        page.get_by_role("textbox", name="搜索词汇").fill("e")
        found = client.get("/api/words?q=e").json()
        pw.expect(page.locator(".word-list-heading")).to_contain_text(str(found["total"]) + " 个词")
        page.locator(".word-row").first.click()
        head = page.locator(".headword-card h2")

        def swipe(x, y, dx, dy):
            page.locator(".headword-card").evaluate(
                """(el,[x,y,dx,dy])=>{
              const fire=(name,left,top)=>{
                const touch=new Touch({identifier:1,target:el,clientX:left,clientY:top})
                el.dispatchEvent(new TouchEvent(name,{bubbles:true,changedTouches:[touch],touches:name==='touchstart'?[touch]:[]}))
              }
              fire('touchstart',x,y)
              fire('touchend',x+dx,y+dy)
            }""",
                [x, y, dx, dy],
            )

        swipe(240, 350, -120, -180)
        swipe(384, 360, -150, 0)
        pw.expect(head).to_have_text(found["items"][0]["text"])
        swipe(240, 350, -160, 12)
        pw.expect(head).to_have_text(found["items"][1]["text"], timeout=2300)
        swipe(120, 350, 140, 8)
        pw.expect(head).to_have_text(found["items"][0]["text"])
