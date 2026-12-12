"""Listen to real recordings without creating a game or changing spaced repetition."""
import os

import pytest

from test_arcade import install
from test_review_resume_browser import url

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built frontend and Chrome")


def test_radio_keeps_language_position_blind_mode_and_bookmarks(client, settings, url, admin_credentials):
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390, "height":844})
        page.set_default_timeout(4500)
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#today")
        page.get_by_role("link",name="原声电台").click()
        player = page.get_by_role("region",name="原声电台")
        pw.expect(player.locator(".station-count")).to_contain_text("1 / 87")
        assert not any(r.endswith(".mp3") for r in requests)
        player.get_by_role("button",name="盲听",exact=True).click()
        assert player.locator(".station-line").count() == 0
        player.get_by_role("button",name="播放原声").click()
        page.wait_for_function("document.querySelector('.station audio').currentTime > 0.03")
        assert any("/media/clips/anime-kosys/" in r and r.endswith(".mp3") for r in requests)
        player.get_by_role("button",name="暂停播放").click()
        player.get_by_role("button",name="下一句",exact=True).click()
        player.get_by_role("button",name="揭晓这句").click()
        player.locator(".station-line").wait_for()
        player.get_by_role("button",name="收藏单词").first.click()
        player.get_by_role("button",name="取消收藏").first.wait_for()
        player.get_by_role("button",name="我的收藏").click()
        pw.expect(player.locator(".station-count")).to_contain_text("1 / 1")
        player.get_by_role("button",name="全部原声").click()
        page.reload()
        pw.expect(player.locator(".station-count")).to_contain_text("2 / 87")
        assert player.locator(".station-line").count() == 0
        page.get_by_role("button",name="英语",exact=True).click()
        pw.expect(player.locator(".station-count")).to_contain_text("1 / 55")
        player.get_by_role("button",name="跟读留白").click()
        player.get_by_role("button",name="播放原声").click()
        page.wait_for_function("document.querySelector('.station audio').currentTime > 0.03")
        player.locator("audio").evaluate("a=>a.currentTime = a.duration-0.1")
        player.get_by_text("轮到你跟读",exact=False).first.wait_for()
        player.get_by_role("button",name="暂停播放").click()
        assert player.locator("audio").evaluate("a=>a.paused")
        player.get_by_role("button",name="顺序播放").click()
        player.get_by_role("button",name="播放原声").click()
        page.wait_for_function("document.querySelector('.station audio').currentTime > 0.03")
        player.locator("audio").evaluate("a=>a.currentTime = a.duration-0.1")
        pw.expect(player.locator(".station-count")).to_contain_text("2 / 55")
        player.get_by_role("button",name="暂停播放").click()
        for width in [320,390,768,1024,1440]:
            page.set_viewport_size({"width":width,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        player.get_by_role("button",name="双语",exact=True).click()
        player.get_by_role("button",name="看原片",exact=True).click()
        page.wait_for_function("document.querySelector('dialog video')?.currentTime > 0")
        page.keyboard.press("Escape")
        assert not errors
        assert not any("/api/tts" in r and "/voices" not in r for r in requests)
        assert client.get("/api/arcade").json()["revision"] == 0
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0


def test_blind_dictation_grades_the_real_line_and_allows_a_second_try(client, settings, url, admin_credentials):
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":320, "height":730})
        page.set_default_timeout(4000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#arcade?mode=radio&lang=en")
        transcript = page.locator(".station-line").inner_text()
        player = page.get_by_role("region",name="原声电台")
        player.get_by_role("button",name="盲听",exact=True).click()
        player.get_by_role("button",name="听写这句").click()
        dialog = page.get_by_role("dialog",name="原声听写")
        draft = dialog.get_by_role("textbox",name="听到的台词")
        dialog.get_by_role("button",name="听原声").click()
        page.wait_for_function("performance.getEntriesByType('resource').some(e=>e.name.endsWith('.mp3'))")
        assert transcript not in dialog.inner_text()
        draft.fill("private extra words")
        dialog.get_by_role("button",name="对照原句").click()
        pw.expect(dialog).to_contain_text(transcript)
        assert dialog.locator(".dict-change").count() > 0
        dialog.get_by_role("button",name="再听写一次").click()
        pw.expect(draft).to_have_value("private extra words")
        assert transcript not in dialog.inner_text()
        draft.fill(transcript.swapcase())
        dialog.get_by_role("button",name="对照原句").click()
        pw.expect(dialog).to_contain_text("全部写对了")
        assert dialog.evaluate("d=>d.scrollWidth <= d.clientWidth")
        dialog.get_by_role("button",name="听写下一句").click()
        pw.expect(draft).to_have_value("")
        dialog.get_by_role("button",name="直接看原句").click()
        pw.expect(dialog.get_by_role("status")).to_have_text("原句与翻译")
        assert not dialog.locator(".dict-change").count()
        page.keyboard.press("Escape")
        pw.expect(player.locator(".station-count")).to_contain_text("2 / 55")
        assert "private extra" not in page.evaluate("JSON.stringify(localStorage)")
        assert client.get("/api/review/stats").json()["today_reviewed"] == 0


def test_radio_opens_at_the_vocabulary_recording_and_search_is_blind_safe(client, settings, url, admin_credentials):
    install(settings)
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390, "height":844})
        page.set_default_timeout(4000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        card = next(c for c in client.get("/api/arcade").json()["cards"] if c["text"] == "fault")
        page.goto(url + "/#vocab?deck=en-scene-clips&word=fault&example=" + str(card["example_id"]))
        page.get_by_role("link",name="去电台跟读").first.click()
        pw.expect(page.locator(".station-line")).to_have_text(card["line"])
        assert page.locator(".station audio").evaluate("a=>a.paused")
        search = page.get_by_role("searchbox", name="搜索原声")
        search.fill("  ROBOTICS ")
        first = page.locator(".station-queue button").first
        pw.expect(first).to_contain_text("robotics")
        first.click()
        pw.expect(page.locator(".station-line")).to_contain_text("robotics")
        page.get_by_role("button",name="盲听",exact=True).click()
        assert not search.count()
        assert "robotics" not in page.locator(".station-queue").inner_text()
        page.goto(url + "/#arcade?mode=radio&lang=en&clip=unknown")
        pw.expect(page.get_by_role("status").filter(has_text="未找到这段原声")).to_be_visible()
        assert page.locator(".station audio").evaluate("a=>a.paused")
