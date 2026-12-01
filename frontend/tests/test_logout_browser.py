from urllib.parse import urlsplit

from test_workbench_browser import URL, browser, expect


def test_logout_failure_keeps_account_until_the_server_confirms(browser):
    page = browser.new_page()
    page.set_default_timeout(2500)
    attempts = []
    def handle(route):
        endpoint = urlsplit(route.request.url).path
        if endpoint == "/api/auth/me":
            route.fulfill(json={"id": 9, "role_id": "user", "display_name": "读者", "permissions": []})
        elif endpoint == "/api/auth/logout":
            attempts.append(endpoint)
            route.fulfill(status=503, json={"detail": "Offline"}) if len(attempts) == 1 else route.fulfill(status=204)
        else:
            route.fulfill(json={})
    try:
        page.route("**/api/**", handle)
        page.goto(URL)
        page.locator(".account-logout").click()
        expect(page.get_by_text("退出请求未确认，当前账号仍保持登录。")).to_be_visible()
        expect(page.locator(".account-name")).to_have_text("读者")
        page.get_by_role("alert").get_by_role("button", name="重试").click()
        expect(page.get_by_role("button", name="登录 Kotobit")).to_be_visible()
        assert len(attempts) == 2
    finally:
        page.close()
