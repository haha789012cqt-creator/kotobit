from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


def test_failed_view_download_keeps_navigation_and_can_reload(browser):
    page = browser.new_page()
    page.set_default_timeout(3500)
    standard = {
        "/api/health": {"status": "ok"}, "/api/auth/me": {"id": 5, "role_id": "user", "permissions": ["vocab.read"]},
        "/api/words": {"items": [], "total": 0}, "/api/decks": [], "/api/tts/voices": {"en": [], "ja": []},
    }
    try:
        page.route("**/api/**", lambda r: r.fulfill(json=standard.get(urlsplit(r.request.url).path, [])))
        failed_view = "**/src/views/ReadingView.tsx*"
        page.route(failed_view, lambda r: r.abort("failed"))
        page.goto(URL + "/#reading")
        message = page.get_by_role("alert").filter(has_text="页面未能加载")
        expect(message).to_be_visible()
        page.get_by_role("link", name="词汇训练").first.click()
        expect(page.get_by_role("heading", name="词汇训练。")).to_be_visible()
        page.get_by_role("link", name="阅读理解").first.click()
        expect(message).to_be_visible()
        page.unroute(failed_view)
        message.get_by_role("button", name="重试").click()
        expect(page.get_by_role("alert").filter(has_text="页面未能加载")).to_have_count(0)
        expect(page.get_by_role("main", name="阅读理解")).to_be_visible()
    finally:
        page.close()
