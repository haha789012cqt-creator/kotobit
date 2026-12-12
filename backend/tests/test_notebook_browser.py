import os

import pytest
from test_review_resume_browser import url as url

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built SPA and Chrome"
)


def test_note_follows_the_word_between_vocabulary_mistakes_and_notebook(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    word = client.get("/api/review/queue?limit=1").json()[0]
    client.post("/api/review/submit", json={"word_id": word["id"], "rating": 1}).raise_for_status()
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 320, "height": 790})
        page.set_default_timeout(3600)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#review?tab=mistakes")
        page.get_by_role("button", name="学习记录").first.click()
        dialog = page.get_by_role("dialog", name="学习记录")
        pw.expect(dialog.locator(".note-timeline button")).to_have_count(1)
        field = dialog.get_by_role("textbox", name="私人笔记")
        field.fill("先记搭配，再记单词")
        dialog.get_by_role("button", name="保存笔记").click()
        pw.expect(dialog).to_contain_text("笔记已保存")
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="我的笔记").click()
        page.locator(".notebook-entry").first.wait_for()
        with page.expect_request("**/api/review/notes/search") as search:
            page.get_by_role("searchbox", name="搜索笔记").fill("先记搭配")
        assert search.value.method == "POST" and search.value.post_data_json["q"] == "先记搭配"
        page.locator(".notebook-entry").first.click()
        pw.expect(field).to_have_value("先记搭配，再记单词")
        assert "先记搭配" not in page.evaluate("JSON.stringify(localStorage)+JSON.stringify(sessionStorage)")
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1280, "height": 870})
        page.goto(url + "/#vocab")
        page.get_by_role("button", name="学习记录").first.click()
        pw.expect(field).to_have_value("先记搭配，再记单词")
        field.fill("另一种记法")
        page.keyboard.press("Escape")
        dialog.get_by_role("button", name="继续编辑").click()
        pw.expect(field).to_have_value("另一种记法")
        key = word["id"]
        user = client.get("/api/auth/me").json()["id"]
        client.put(
            f"/api/review/notes/{key}", json={"text": "手机上刚写的", "version": 1, "expected_user_id": user}
        ).raise_for_status()
        dialog.get_by_role("button", name="保存笔记").click()
        pw.expect(dialog).to_contain_text("手机上刚写的")
        pw.expect(field).to_have_value("另一种记法")
        dialog.get_by_role("button", name="使用最新内容").click()
        pw.expect(field).to_have_value("手机上刚写的")
        field.fill("")
        dialog.get_by_role("button", name="清空笔记").click()
        dialog.get_by_role("button", name="确认清空").click()
        pw.expect(dialog).to_contain_text("已清空")
        assert client.get("/api/review/notes").json()["total"] == 0
        assert client.get("/api/review/stats").json()["today_reviewed"] == 1


def test_no_note_or_solution_leaks_before_a_flashcard_is_revealed(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(3500)
        page.route("**/api/tts", lambda r: r.fulfill(status=403, json={}))
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#today")
        page.get_by_role("button", name="开始学习").click()
        page.locator(".flashcard-headword").wait_for()
        assert page.get_by_role("button", name="学习记录").count() == 0
        page.get_by_role("button", name="翻看答案").click()
        page.get_by_role("button", name="学习记录").click()
        dialog = page.get_by_role("dialog", name="学习记录")
        dialog.get_by_role("textbox", name="私人笔记").fill("tip")
        dialog.get_by_role("button", name="保存笔记").click()
        pw.expect(dialog).to_contain_text("已保存")
        dialog.get_by_role("button", name="关闭").focus()
        page.keyboard.press("3")
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0
        page.keyboard.press("Escape")
        page.locator(".rating.rate-3").click()
        pw.expect(page.locator(".hud-progress b")).to_have_text("2")


def test_empty_notebook_returns_to_practice_and_tabs_keep_their_links(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(3500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#review?tab=notes")
        page.get_by_role("link", name="去练习").click()
        page.locator(".launch-btn").wait_for()
        page.get_by_role("button", name="我的笔记").click()
        page.wait_for_url("**/#review?tab=notes")
        page.get_by_role("button", name="顽固错题本").click()
        page.reload()
        page.get_by_role("region", name="我的错题本").wait_for()
        page.go_back()
        page.get_by_role("link", name="去练习").wait_for()


def test_vocabulary_bookmarks_refresh_the_list_and_cannot_follow_a_changed_login(
    client, url, admin_credentials
):
    from test_auth_rbac import register, patch_user, PASSWORD

    session, user = register(client.app, "18217778192")
    patch_user(client, user, permissions_override=["vocab.read"])
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 1360, "height": 860})
        page.set_default_timeout(4000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab")
        save = page.get_by_role("button", name="收入生词本", exact=True)
        save.wait_for()
        assert page.request.post(url + "/api/auth/logout").ok
        assert page.request.post(
            url + "/api/auth/login", data={"phone": user["phone"], "password": PASSWORD}
        ).ok
        with page.expect_response(lambda r: "/save" in r.url and r.request.method == "POST") as result:
            save.click()
        assert result.value.status == 409
        assert session.get("/api/words", params={"deck_id": user["personal_deck_id"]}).json()["total"] == 0
        page.reload()
        save.click()
        tab = page.locator(".deck-tabs button").filter(has_text="我的生词本")
        pw.expect(tab.locator(".deck-count")).to_have_text("1")
        page.locator(".word-list .word-row").nth(1).click()
        page.locator(".word-list .word-row").first.click()
        page.get_by_role("button", name="已在生词本", exact=True).click()
        pw.expect(tab.locator(".deck-count")).to_have_text("0")
