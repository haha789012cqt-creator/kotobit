"""Guest learners can try a Japanese anime or an English film without an account."""
import pytest

from test_workbench_browser import URL, browser, expect


@pytest.mark.parametrize("width", [390, 1280])
def test_guest_can_try_both_languages_without_signing_in(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 844})
    try:
        page.route("**/api/auth/me", lambda route: route.fulfill(status=401, body="{}"))
        page.goto(URL)
        demo = page.get_by_role("region", name="免登录视频练习")
        expect(demo.get_by_role("button", name="日语动画")).to_have_attribute("aria-pressed", "true")
        expect(demo.locator("video")).to_have_attribute("preload", "none")
        demo.locator("video").evaluate("v => v.play()")
        page.wait_for_function("document.querySelector('video').currentTime > 0.05")
        demo.get_by_role("button", name="自己的部门和姓名", exact=True).click()
        expect(demo.get_by_text("お電話ありがとうございます。京姫鉄道広報課、英賀保と申します。", exact=True)).to_be_visible()
        demo.get_by_role("button", name="换一道").click()
        demo.get_by_role("button", name="铁桥", exact=True).click()
        expect(demo.get_by_text("汽車が鉄橋を渡ります。", exact=True)).to_be_visible()
        demo.get_by_role("button", name="英语电影").click()
        demo.get_by_role("button", name="让对方看风景", exact=True).click()
        expect(demo.get_by_text("Watch out! Watch out!", exact=True)).to_be_visible()
        demo.get_by_role("button", name="换一道").click()
        demo.get_by_role("button", name="安慰对方", exact=True).click()
        expect(demo.get_by_text("Nothing to worry about.", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="登录 Kotobit")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


def test_guest_can_choose_the_student_council_preview_and_continue_to_the_exact_word(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    page.set_default_timeout(3000)
    external = []
    try:
        page.route("**/api/auth/me",lambda r:r.fulfill(status=401,body="{}"))
        page.route("**/api/decks/guest-samples",lambda r:r.fulfill(json=[{"deck":"anime-seitokai-ana","word":"遅刻"}]))
        page.route("**/www.youtube-nocookie.com/**",lambda r:(external.append(r.request.url),r.fulfill(body="<html></html>",content_type="text/html")))
        page.goto(URL+"/#vocab?deck=anime-seitokai-ana")
        demo=page.get_by_role("region",name="免登录视频练习")
        select=demo.get_by_label("试听作品")
        expect(select).to_have_value("anime-seitokai-ana")
        assert external == [] and demo.locator("iframe").count()==0
        demo.get_by_role("button",name="播放官方片段").click()
        expect(demo.locator("iframe")).to_have_attribute("src", "https://www.youtube-nocookie.com/embed/nHiaLaCVxmg?autoplay=1&playsinline=1&start=34&end=37")
        demo.get_by_role("button",name="要迟到了",exact=True).click()
        demo.get_by_role("button",name="登录后继续学「遅刻」").click()
        expect(page.get_by_role("textbox",name="手机号")).to_be_focused()
        assert "deck=anime-seitokai-ana" in page.url and "%E9%81%85%E5%88%BB" in page.url
    finally:
        page.close()


def test_guest_can_hide_the_video_then_reveal_and_replay_the_scene(browser):
    page = browser.new_page(viewport={"width":320,"height":710})
    page.set_default_timeout(2500)
    try:
        page.route("**/api/auth/me",lambda r:r.fulfill(status=401,body="{}"))
        page.goto(URL)
        demo = page.get_by_role("region",name="免登录视频练习")
        demo.get_by_role("button",name="盲听",exact=True).click()
        expect(demo.locator("video")).to_have_css("opacity","0")
        demo.get_by_role("button",name="播放原声").click()
        page.wait_for_function("document.querySelector('video').currentTime > 0.01")
        demo.get_by_role("button", name="自己的部门和姓名", exact=True).click()
        expect(demo.locator("video")).to_have_css("opacity","1")
        demo.get_by_role("button",name="重播片段").click()
        page.wait_for_function("!document.querySelector('video').paused")
        demo.get_by_role("button",name="换一道").click()
        expect(demo.locator("video")).to_have_css("opacity","0")
        demo.get_by_role("button",name="英语电影").click()
        expect(demo.locator("video")).to_have_css("opacity","0")
        page.get_by_role("button",name="前往登录").click()
        expect(page.locator("#auth-phone")).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


def test_local_guest_sample_has_an_explicit_play_button_before_native_controls(browser):
    page = browser.new_page(viewport={"width":390,"height":844})
    page.set_default_timeout(2200)
    try:
        page.route("**/api/auth/me",lambda r:r.fulfill(status=401,body="{}"))
        page.goto(URL)
        demo = page.get_by_role("region",name="免登录视频练习")
        demo.get_by_role("button",name="播放试听片段").click()
        page.wait_for_function("document.querySelector('video').controls && document.querySelector('video').currentTime > 0.01")
        demo.get_by_role("button",name="英语电影").click()
        expect(demo.get_by_role("button",name="播放试听片段")).to_be_visible()
    finally:
        page.close()
