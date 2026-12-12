"""Exercise real in-browser PDF parsing, editing, and text extraction with a deterministic test gateway."""

import io
import os

import pytest
from pydantic import SecretStr
from test_auth_rbac import PASSWORD, patch_user, register
from test_review_resume_browser import url as url

from app import llm

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires Chrome and a production bundle"
)
pw = pytest.importorskip("playwright.sync_api")
pdf = pytest.importorskip("pypdf")
canvas = pytest.importorskip("reportlab.pdfgen.canvas")


def document(*, blank=False):
    stream = io.BytesIO()
    c = canvas.Canvas(stream, pagesize=(500, 600))
    c.setFillColorRGB(0.1, 0.25, 0.47)
    c.rect(24, 480, 452, 90, stroke=0, fill=1)
    if not blank:
        c.setFillColorRGB(1, 1, 1)
        c.setFont("Helvetica-Bold", 22)
        c.drawString(38, 525, "Look at the night sky")
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica", 12)
        c.drawString(38, 436, "Wait for your eyes to adjust.")
        c.drawString(38, 302, "2026-12-12")
        c.showPage()
        c.drawString(38, 525, "This page should remain unchanged.")
    c.showPage()
    c.save()
    return stream.getvalue()


def upload(page, blob):
    page.locator('input[type=file][accept*="pdf"]').set_input_files(
        {"name": "sky.pdf", "mimeType": "application/pdf", "buffer": blob}
    )


def test_pdf_upload_translation_review_and_export(client, url, settings, admin_credentials, monkeypatch):
    calls = []
    settings.LLM_API_KEY = SecretStr("test-key")

    async def translate(segments, target_lang, *, context, style):
        calls.append((segments, target_lang, context, style))
        return ["仰望夜空", "等待眼睛适应光线。"]

    monkeypatch.setattr(llm, "translate_document", translate)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 1340, "height": 900})
        page.set_default_timeout(8500)
        errors = []
        posts = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: posts.append(r) if r.method == "POST" else None)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench")
        page.get_by_role("button", name="PDF 翻译").click()
        upload(page, document())
        page.get_by_role("img", name="PDF 第 1 页").wait_for()
        assert not calls and not posts
        page.get_by_label("翻译页码").fill("1")
        page.get_by_role("button", name="开始翻译 PDF").click()
        field = page.get_by_label("第 1 页第 1 段译文")
        pw.expect(field).to_have_value("仰望夜空")
        assert len(calls) == 1 and calls[0][0] == ["Look at the night sky", "Wait for your eyes to adjust."]
        assert calls[0][1] == "zh" and len(posts) == 1
        assert "sky.pdf" not in posts[0].post_data and "remain unchanged" not in posts[0].post_data
        field.fill("一起看星星")
        page.get_by_role("button", name="译文预览").click()
        page.locator(".pdf-sheet[data-translated=true]").wait_for()
        for width in (320, 390, 768, 1250):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        with page.expect_download() as download:
            page.get_by_role("button", name="导出译文 PDF").click()
        reader = pdf.PdfReader(download.value.path())
        assert len(reader.pages) == 2
        first = reader.pages[0].extract_text()
        assert "一起看星星" in first and "等待眼睛适应光线。" in first and "2026-12-12" in first
        assert "Look at the night sky" not in first and "Wait for your" not in first
        assert "This page should remain unchanged." in reader.pages[1].extract_text()
        assert len(calls) == 1 and not errors
        assert client.get("/api/ai/history").json()["total"] == 0


def test_manual_translation_error_states_and_no_charges(client, url, admin_credentials):
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(8000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench?tab=pdf")
        upload(page, b"invalid")
        pw.expect(page.get_by_role("alert")).to_contain_text("PDF")
        upload(page, document(blank=True))
        pw.expect(page.locator(".pdf-lab")).to_contain_text("没有可替换的文字")
        upload(page, document())
        page.get_by_label("PDF 目标语言").select_option("ja")
        field = page.get_by_label("第 1 页第 1 段译文")
        field.fill("星" * 600)
        page.get_by_role("button", name="导出译文 PDF").click()
        pw.expect(page.locator(".pdf-lab")).to_contain_text("放不下", timeout=12000)
        field.fill("星空を見よう")
        with page.expect_download() as download:
            page.get_by_role("button", name="导出译文 PDF").click()
        text = pdf.PdfReader(download.value.path()).pages[0].extract_text()
        assert "星空を見よう" in text and "Wait for your eyes" in text
        assert client.get("/api/auth/me").json()["ai_used_today"] == 0


def test_pdf_requires_text_translation_permission(client, url):
    _, user = register(client.app, "18217778613")
    patch_user(client, user, permissions_override=["ai.correct"])
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        assert page.request.post(
            url + "/api/auth/login", data={"phone": user["phone"], "password": PASSWORD}
        ).ok
        page.goto(url + "/#workbench?tab=pdf")
        page.get_by_role("button", name="表达纠错", exact=True).wait_for()
        assert not page.get_by_role("button", name="PDF 翻译").count()
        assert not page.locator(".pdf-lab").count()


@pytest.mark.parametrize("width,height", [(1230, 900), (390, 844)])
def test_scanned_page_sends_only_the_selected_crop_and_exports_selectable_text(
    client, url, settings, admin_credentials, monkeypatch, width, height
):
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader

    fixture = Image.new("RGB", (500, 600), "white")
    painter = ImageDraw.Draw(fixture)
    painter.text((52, 60), "Ocean", fill="black", font_size=26)
    painter.rectangle((55, 360, 220, 500), fill="green")
    stream = io.BytesIO()
    c = canvas.Canvas(stream, pagesize=(500, 600))
    c.drawImage(ImageReader(fixture), 0, 0, 500, 600)
    c.showPage()
    c.save()
    crops = []

    async def image_call(blob, mime_type, target_lang):
        im = Image.open(io.BytesIO(blob)).convert("RGB")
        assert im.width < 1000 and im.height < 400
        assert im.getchannel("G").getextrema()[1] == 255
        assert im.getchannel("R").tobytes() == im.getchannel("G").tobytes()
        crops.append((mime_type, target_lang))
        return {
            "original_text": "Ocean",
            "translation": "海洋",
            "detected_lang": "en",
            "notes": "",
            "vocab": [],
        }

    settings.LLM_API_KEY = SecretStr("local-test")
    monkeypatch.setattr(llm, "translate_image", image_call)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.set_default_timeout(7500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench?tab=pdf")
        upload(page, stream.getvalue())
        page.get_by_role("button", name="框选文字").click()
        bounds = page.locator(".pdf-sheet canvas").bounding_box()
        x, y = bounds["x"], bounds["y"]
        assert 0 < y and y + 0.17 * bounds["height"] < height
        page.mouse.move(x + 0.08 * bounds["width"], y + 0.08 * bounds["height"])
        page.mouse.down()
        page.mouse.move(x + 0.43 * bounds["width"], y + 0.17 * bounds["height"], steps=10)
        page.mouse.up()
        field = page.get_by_label("第 1 页第 1 段译文")
        field.wait_for()
        assert not crops
        page.get_by_role("button", name="识别并翻译选区").click()
        pw.expect(field).to_have_value("海洋")
        assert crops == [("image/jpeg", "zh")]
        with page.expect_download() as saved:
            page.get_by_role("button", name="导出译文 PDF").click()
        result = pdf.PdfReader(saved.value.path()).pages[0]
        assert "海洋" in result.extract_text() and len(result.images) == 1
        assert client.get("/api/ai/history").json()["total"] == 0
        page.get_by_role("button", name="移除选区").click()
        pw.expect(page.get_by_role("button", name="导出译文 PDF")).to_be_disabled()


def test_sample_opens_locally_and_parallel_text_export_does_not_change_regular_export(
    client, url, admin_credentials
):
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(8000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench?tab=pdf")
        page.get_by_role("button", name="试用示例 PDF").click()
        field = page.get_by_label("第 1 页第 2 段译文", exact=True)
        field.fill("海边一夜")
        page.get_by_role("button", name="文本翻译", exact=True).click()
        page.get_by_role("button", name="PDF 翻译").click()
        pw.expect(field).to_have_value("海边一夜")
        page.get_by_role("checkbox", name="原译对照").check()
        with page.expect_download() as download:
            page.get_by_role("button", name="导出对照 PDF").click()
        reader = pdf.PdfReader(download.value.path())
        assert len(reader.pages) == 2 and "A night by the sea" in reader.pages[0].extract_text()
        assert "海边一夜" in reader.pages[1].extract_text()
        assert "A night by the sea" not in reader.pages[1].extract_text()
        page.get_by_role("checkbox", name="原译对照").uncheck()
        with page.expect_download() as download:
            page.get_by_role("button", name="导出译文 PDF").click()
        assert len(pdf.PdfReader(download.value.path()).pages) == 1
        assert client.get("/api/auth/me").json()["ai_used_today"] == 0


def test_partial_failure_resumes_pending_text_keeps_edits_and_skipped_blocks(
    client, url, settings, admin_credentials, monkeypatch
):
    calls = []
    settings.LLM_API_KEY = SecretStr("local-test")

    async def fake(segments, target_lang, *, context, style):
        calls.append(segments)
        if len(calls) == 2:
            raise llm.LLMUpstreamError("临时中断")
        return ["译文" + str(i) for i, _ in enumerate(segments)]

    monkeypatch.setattr(llm, "translate_document", fake)
    stream = io.BytesIO()
    c = canvas.Canvas(stream, pagesize=(500, 800))
    for i in range(27):
        c.drawString(40, 748 - i * 25, f"Test line number {i}.")
    c.showPage()
    c.save()
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(5500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench?tab=pdf")
        upload(page, stream.getvalue())
        field = page.get_by_label("第 1 页第 1 段译文", exact=True)
        field.fill("手动翻译")
        page.get_by_role("checkbox", name="保留原文").nth(1).check()
        page.get_by_role("button", name="开始翻译 PDF").click()
        pw.expect(page.get_by_role("alert")).to_contain_text("临时中断")
        page.get_by_role("button", name="继续翻译").click()
        pw.expect(page.get_by_role("status").filter(has_text="翻译完成")).to_be_visible()
        assert list(map(len, calls)) == [24, 1, 1]
        assert calls[0][0] == "Test line number 2." and calls[1] == calls[2]
        pw.expect(field).to_have_value("手动翻译")
        assert client.get("/api/auth/me").json()["ai_used_today"] == 2


def test_password_protected_docs_are_rejected_before_sending_any_text(client, url, admin_credentials):
    buf = io.BytesIO()
    protected = pdf.PdfWriter(clone_from=io.BytesIO(document()))
    protected.encrypt("locked-for-test")
    protected.write(buf)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        page.set_default_timeout(6000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        calls = []
        page.on("request", lambda req: calls.append(req.url) if req.method == "POST" else None)
        page.goto(url + "/#workbench?tab=pdf")
        upload(page, buf.getvalue())
        pw.expect(page.get_by_role("alert")).to_contain_text("加密")
        assert not calls


def test_export_shows_overflow_on_affected_page_and_honors_keep_original(client, url, admin_credentials):
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(6500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#workbench?tab=pdf")
        upload(page, document())
        page.get_by_label("第 1 页第 1 段译文", exact=True).fill("新标题")
        page.get_by_label("查看页码").select_option("2")
        page.get_by_label("第 2 页第 1 段译文", exact=True).fill("星" * 700)
        page.get_by_label("查看页码").select_option("1")
        page.get_by_role("button", name="导出译文 PDF").click()
        pw.expect(page.locator(".pdf-blocks article").first).to_contain_text("放不下")
        page.get_by_role("checkbox", name="保留原文").first.check()
        page.get_by_role("checkbox", name="原译对照").check()
        with page.expect_download() as saved:
            page.get_by_role("button", name="导出对照 PDF").click()
        result = pdf.PdfReader(saved.value.path())
        assert len(result.pages) == 3 and "Look at the night sky" in result.pages[0].extract_text()
        assert "新标题" in result.pages[1].extract_text()
        assert "This page should remain unchanged." in result.pages[2].extract_text()
