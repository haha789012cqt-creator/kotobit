import os
from datetime import datetime, timedelta, UTC

import pytest
from test_learning_features import add_word, set_state
from test_review_resume_browser import url as url

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built SPA and Chrome"
)


def test_filter_mask_select_and_practice_mistakes_across_pages(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    owner = client.get("/api/auth/me").json()["id"]
    keys = []
    for i in range(14):
        key = add_word("case-" + str(i))
        set_state(owner, key, lapses=14 - i, due=datetime.now(UTC) - timedelta(days=1))
        keys.append(key)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 320, "height": 820})
        page.set_default_timeout(4200)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#review?tab=mistakes")
        book = page.get_by_role("region", name="我的错题本")
        book.get_by_role("button", name="已到期", exact=True).click()
        pw.expect(book.locator(".mistake-item")).to_have_count(12)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        book.get_by_role("button", name="遮住释义").click()
        assert "词义" not in book.locator(".mistake-item").first.inner_text()
        book.get_by_role("button", name="揭晓释义").first.click()
        pw.expect(book.locator(".mistake-item").first).to_contain_text("词义")
        book.get_by_role("checkbox", name="选择 case-0", exact=True).check()
        book.get_by_role("button", name="下一页").click()
        book.get_by_role("checkbox", name="选择 case-12", exact=True).check()
        book.get_by_role("button", name="练选中的 2 词").click()
        page.locator(".practice-hud").wait_for()
        checkpoint = page.evaluate("JSON.parse(localStorage.getItem('kotobit:review:v1:u'+%d))" % owner)
        assert checkpoint["ids"] == [keys[0], keys[12]]
        page.get_by_role("button", name="退出", exact=True).click()
        page.get_by_role("button", name="顽固错题本").click()
        pw.expect(book).to_contain_text("上次练习尚未结束")
        book.get_by_role("searchbox", name="搜索错词").fill("case-13")
        pw.expect(book.locator(".mistake-item")).to_have_count(1)
        book.get_by_role("button", name="标为已掌握").click()
        page.get_by_role("dialog").get_by_role("button", name="确认标熟").click()
        pw.expect(book).to_contain_text("没有匹配")
        page.reload()
        assert client.get("/api/review/mistakes").json()["total"] == 13


def test_reading_receives_only_the_selected_accounts_words_without_storing_plaintext(
    client, url, admin_credentials
):
    pw = pytest.importorskip("playwright.sync_api")
    owner = client.get("/api/auth/me").json()["id"]
    for i in range(5):
        set_state(owner, add_word("reading-case-" + str(i)), lapses=1)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(3800)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.add_init_script(
            "sessionStorage.setItem('kotobit_reading_mistake_words',JSON.stringify({lang:'en',word_ids:[1,2,3,4],words:['private-previous-user']}))"
        )
        page.goto(url + "/#reading")
        page.locator(".work-tabs").first.wait_for()
        assert "private-previous-user" not in page.locator("main").inner_text()
        page.goto(url + "/#review?tab=mistakes")
        book = page.get_by_role("region", name="我的错题本")
        for i in range(4):
            book.get_by_role("checkbox", name="选择 reading-case-" + str(i)).check()
        book.get_by_role("button", name="用错词生成定制阅读").click()
        banner = page.locator(".mistake-preset-banner")
        pw.expect(banner).to_contain_text("reading-case-2")
        pw.expect(banner).not_to_contain_text("reading-case-4")
        assert "reading-case" not in page.evaluate("JSON.stringify(sessionStorage)")
