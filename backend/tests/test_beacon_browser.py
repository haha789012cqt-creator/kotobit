"""Real challenge, dropped response, correction and warmup on the built site."""

import os

import pytest
from test_beacon import seed
from test_review_resume_browser import url as url

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built SPA and Chrome"
)


def test_beacon_can_resume_an_interrupted_round_and_fix_only_the_missed_words(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    words = seed(client, (1, 2, 3))
    board = client.get("/api/review/beacon").json()
    ids = [item["id"] for item in board["items"]]
    posts = []

    def drop_once(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            if len(posts) == 1:
                assert route.fetch().ok
                route.abort("internetdisconnected")
                return
        route.continue_()

    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(3900)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/api/review/beacon*", drop_once)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#today")
        page.get_by_role("link", name="记忆灯塔").click()
        game = page.get_by_role("region", name="记忆灯塔")
        field = game.get_by_role("textbox", name="写出原词")
        field.wait_for()
        for width in [320, 390, 760, 768, 931, 1280, 1440]:
            page.set_viewport_size({"width": width, "height": 820})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        assert words[ids[0]]["text"] not in game.inner_text()
        field.fill(words[ids[0]]["text"])
        field.press("Enter")
        game.get_by_role("button", name="重试", exact=True).click()
        game.get_by_text("独立答对", exact=True).first.wait_for()
        assert posts[0] == posts[1]
        game.get_by_role("button", name="下一题").click()
        game.get_by_role("button", name="看提示").click()
        game.locator(".beacon-hint").wait_for()
        page.reload()
        game.locator(".beacon-hint").wait_for()
        field.fill(words[ids[1]]["text"])
        field.press("Enter")
        game.get_by_text("提示后答对", exact=True).first.wait_for()
        game.get_by_role("button", name="下一题").click()
        field.fill("my-private-test-answer")
        game.get_by_role("button", name="确认答案").click()
        game.get_by_role("button", name="查看战报").click()
        pw.expect(game.locator(".beacon-score")).to_contain_text("1 / 3")
        page.set_viewport_size({"width": 320, "height": 800})
        game.get_by_role("button", name="补练 2 词").click()
        field.fill("still not right")
        field.press("Enter")
        game.get_by_text("这次还没想起来", exact=True).wait_for()
        game.get_by_role("button", name="下一题").click()
        field.fill(words[ids[2]]["text"])
        field.press("Enter")
        game.get_by_role("button", name="查看战报").click()
        game.get_by_role("button", name="补练 1 词").click()
        field.fill(words[ids[1]]["text"])
        field.press("Enter")
        game.get_by_role("button", name="查看战报").click()
        pw.expect(game.locator(".beacon-score")).to_contain_text("1 / 3")
        pw.expect(game).to_contain_text("补练完成")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert "my-private-test-answer" not in page.evaluate("JSON.stringify(localStorage)")
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0
        assert not errors


def test_beacon_handles_no_words_then_same_day_warmup(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 320, "height": 785})
        page.set_default_timeout(3400)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#today?view=beacon")
        game = page.get_by_role("region", name="记忆灯塔")
        game.get_by_role("link", name="去学单词").wait_for()
        seed(client, (0,))
        page.reload()
        pw.expect(game).to_contain_text("当日热身")
        game.get_by_role("button", name="想不起来").click()
        game.get_by_role("button", name="查看战报").click()
        pw.expect(game).to_contain_text("不计入隔天成绩")
        game.get_by_role("link", name="返回今日学习").click()
        page.locator(".trip-hero").wait_for()
