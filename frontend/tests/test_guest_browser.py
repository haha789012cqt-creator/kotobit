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
