"""Smoke the built app against a real SQLite catalog and a dropped battle acknowledgement."""
import os

import pytest

from test_arcade import install
from test_review_resume_browser import url

pytestmark = pytest.mark.skipif(os.environ.get("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires Chrome and a built SPA")


def test_arcade_plays_original_media_and_recovers_its_exact_battle(client, url, settings, admin_credentials):
    playwright = pytest.importorskip("playwright.sync_api")
    install(settings)
    with playwright.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(5000)
        errors, requests, answers = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: requests.append(req.url))

        def drop_one(route):
            if route.request.method == "POST" and route.request.post_data_json["action"] == "answer":
                answers.append(route.request.post_data_json)
                if len(answers) == 1:
                    assert route.fetch().ok
                    route.abort("internetdisconnected")
                    return
            route.continue_()

        page.route("**/api/arcade", drop_one)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#vocab")
        assert not any("/api/arcade" in r for r in requests)
        page.get_by_role("link", name="游戏厅", exact=True).first.click()
        page.get_by_role("button", name="开始远征").click()
        page.get_by_role("button", name="冒险地图").click()
        playwright.expect(page.locator(".arcade .pin")).to_have_count(6)
        page.locator(".pin").last.click()
        page.get_by_role("button", name="招式预览").click()
        playwright.expect(page.locator("dialog .theatre")).to_be_visible()
        page.keyboard.press("Escape")
        page.locator(".q-option").filter(has_text="努力，加油").click()
        page.get_by_role("button", name="重试", exact=True).click()
        playwright.expect(page.locator(".q-feedback")).to_contain_text("10 XP")
        assert answers[0] == answers[1]
        page.get_by_role("button", name="看原片").click()
        page.wait_for_function("document.querySelector('dialog video')?.currentTime > 0")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="收藏单词").click()
        playwright.expect(page.get_by_role("button", name="取消收藏", exact=True)).to_be_visible()
        page.reload()
        playwright.expect(page.locator(".q-feedback")).to_contain_text("頑張ります")
        page.get_by_role("button", name="下一回合").click()
        page.wait_for_function("performance.getEntriesByType('resource').some(e=>e.name.endsWith('.mp3'))")
        assert any("/media/clips/anime-kosys/" in r and r.endswith(".mp3") for r in requests)
        assert not any(r.endswith("/api/tts") for r in requests)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert client.get("/api/arcade").json()["profile"]["xp"] == 10
        assert not errors
