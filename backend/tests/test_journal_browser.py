"""Exercise the actual built frontend, SQLite reviews and postcard exports."""
import os

import pytest

from test_review_resume_browser import url
from test_arcade import Arcade

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built frontend and Chrome")


def test_five_word_trip_resumes_and_exports_without_grading_the_replay(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390,"height":844}, reduced_motion="reduce")
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/api/tts", lambda route: route.fulfill(status=403, json={"detail":"Offline"}))
        page.goto(url)
        page.locator("#auth-phone").fill(admin_credentials["phone"])
        page.locator('input[type=password]').fill(admin_credentials["password"])
        page.get_by_role("button", name="登录 Kotobit").click()
        page.get_by_role("main", name="今日学习").wait_for()
        for width in [320,390,760,765,931,1121,1280,1440]:
            page.set_viewport_size({"width":width, "height":870})
            page.locator(".trip-hero").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        page.get_by_role("button", name="调整计划").click()
        page.get_by_label("每日新词目标").fill("7")
        page.get_by_role("button", name="保存计划").click()
        pw.expect(page.get_by_role("dialog")).to_have_count(0)
        page.get_by_role("button", name="开始学习", exact=True).click()
        page.locator(".flashcard-headword").wait_for()
        for i in range(5):
            pw.expect(page.locator(".hud-progress b")).to_have_text(str(i + 1))
            page.get_by_role("button", name="翻看答案").click()
            if i == 1:
                page.goto(url + "/#today")
                page.reload()
                page.get_by_role("button", name="继续上次练习").click()
            page.locator(".rating.rate-3").click()
        page.get_by_role("link", name="查看今日明信片").click()
        dialog = page.get_by_role("dialog")
        pw.expect(dialog.locator(".post-word")).to_have_count(5)
        with page.expect_download() as downloaded:
            dialog.get_by_role("button", name="保存图片").click()
        assert downloaded.value.path().read_bytes().startswith(b"\x89PNG")
        page.set_viewport_size({"width":320, "height":650})
        dialog.get_by_role("button", name="回信挑战").click()
        for i in range(5):
            dialog.locator(".reply-choice").first.click()
            dialog.get_by_role("button", name="查看结果" if i == 4 else "下一题").click()
        pw.expect(dialog).to_contain_text("答对")
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth")
        page.keyboard.press("Escape")
        assert client.get("/api/review/stats").json()["today_reviewed"] == 5
        assert client.get("/api/review/journal").json()["next_count"] == 2
        assert not errors


def test_arcade_mistake_can_be_recalled_from_today(client, url, settings, admin_credentials):
    game = Arcade(client,settings)
    game.send("stage", stage=0)
    wrong = game.answer(False)["word"]
    word = next(c["text"] for c in game.data["cards"] if c["id"] == wrong)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(4000)
        assert page.request.post(url+"/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#today")
        page.get_by_role("button", name="复习游戏错词").click()
        pw.expect(page.locator(".flashcard-headword")).to_contain_text(word)
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0


def test_daily_flashcards_offer_context_and_a_review_calendar(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":320,"height":780})
        page.set_default_timeout(3000)
        page.route("**/api/tts",lambda r:r.fulfill(status=403,json={"detail":"Offline"}))
        assert page.request.post(url+"/api/auth/login",data=admin_credentials).ok
        client.patch("/api/review/plan",json={"daily_new_goal":1}).raise_for_status()
        page.goto(url+"/#today")
        page.get_by_role("button",name="开始学习").click()
        page.get_by_role("button",name="看看例句").click()
        pw.expect(page.locator(".flash-hint")).to_contain_text("figure out")
        assert page.locator(".flashcard-back").count() == 0
        page.keyboard.press("Space")
        page.locator(".rating.rate-3").click()
        page.get_by_text("本轮词汇",exact=False).first.click()
        pw.expect(page.locator(".trip-recap")).to_contain_text("figure out")
        pw.expect(page.locator(".trip-recap time")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_pick_a_film_deck_without_replacing_an_active_round(client, url, settings, admin_credentials):
    from test_arcade import install
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(3500)
        assert page.request.post(url+"/api/auth/login",data=admin_credentials).ok
        client.patch("/api/review/plan",json={"daily_new_goal":9,"daily_review_goal":22}).raise_for_status()
        page.goto(url+"/#vocab?deck=en-scene-clips")
        page.get_by_role("button",name="练这本").click()
        dialog = page.get_by_role("dialog",name="词书练习")
        dialog.get_by_role("button",name="先练 5 词").click()
        page.locator(".flashcard-headword").wait_for()
        assert client.get("/api/review/plan").json()["active_deck_id"] == ""
        original = page.locator(".flashcard-headword").inner_text()
        page.goto(url+"/#vocab?deck=anime-kosys")
        page.get_by_role("button",name="练这本").click()
        pw.expect(dialog).to_contain_text("还有一轮练习未完成")
        dialog.get_by_role("button",name="设为主攻词书").click()
        page.get_by_role("main",name="今日学习").wait_for()
        plan=client.get("/api/review/plan").json()
        assert (plan["active_deck_id"],plan["daily_new_goal"],plan["daily_review_goal"]) == ("anime-kosys",9,22)
        page.get_by_role("button",name="继续上次练习").click()
        pw.expect(page.locator(".flashcard-headword")).to_have_text(original)
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0
