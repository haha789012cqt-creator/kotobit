"""Run with KOTOBIT_BROWSER_TESTS=1, a current frontend build, Playwright and Google Chrome."""
import os
from urllib.parse import urlsplit

import pytest
from pydantic import SecretStr

from app import llm
from app.config import PROJECT_DIR
from app.db import connect


@pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Opt-in production-bundle browser test")
@pytest.mark.parametrize("failure", ["offline", "503"])
def test_saved_translation_survives_failed_session_refresh(client, settings, monkeypatch, failure):
    browser_api = pytest.importorskip("playwright.sync_api")
    assert (PROJECT_DIR / "frontend/dist/index.html").is_file(), "Build frontend/dist before running browser tests"
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr("local-test-key"))

    async def translate(text, target_lang, include_vocab, *, context, style):
        assert text == "A saved sentence" and (context, style) == ("雨后告别", "literal")
        return {"source_lang": "en", "target_lang": target_lang, "translation": "已保存的译文", "notes": "", "vocab": []}

    monkeypatch.setattr(llm, "translate_text", translate)
    saved, disconnected = False, False

    def serve(route):
        nonlocal saved, disconnected
        req = route.request
        url = urlsplit(req.url)
        if url.hostname != "kotobit.test":
            route.abort()
            return
        if url.path == "/api/auth/me" and saved and not disconnected:
            disconnected = True
            if failure == "offline":
                route.abort("internetdisconnected")
            else:
                route.fulfill(status=503, json={"detail": "Temporary failure"})
            return
        response = client.request(req.method, url.path + ("?" + url.query if url.query else ""),
                                  content=req.post_data_buffer, headers={"content-type": req.headers.get("content-type", "")})
        if url.path == "/api/ai/translate":
            assert response.is_success
            with connect() as db:
                row = db.execute("SELECT input_text FROM ai_history WHERE kind = 'translate'").fetchone()
                assert row["input_text"] == "A saved sentence"
            saved = True
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "application/octet-stream"))

    with browser_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        try:
            page = browser.new_page()
            page.route("**/*", serve)
            page.goto("http://kotobit.test/#workbench")
            page.get_by_placeholder("在这里输入或粘贴原文…").fill("A saved sentence")
            page.get_by_label("语境（选填）").fill("雨后告别")
            page.get_by_label("翻译偏好").select_option("literal")
            page.get_by_role("button", name="开始翻译").click()
            browser_api.expect(page.locator(".work-result:visible")).to_contain_text("已保存的译文")
            browser_api.expect(page.get_by_text("暂时无法刷新账号信息。")).to_be_visible()
            assert saved and disconnected
            page.get_by_role("button", name="重试").click()
            browser_api.expect(page.get_by_text("暂时无法刷新账号信息。")).to_have_count(0)
            browser_api.expect(page.locator(".work-result:visible")).to_contain_text("已保存的译文")
            history = client.get("/api/ai/history").json()
            assert history["total"] == 1
            assert history["items"][0]["translation_options"] == {"context": "雨后告别", "style": "literal"}
        finally:
            browser.close()
