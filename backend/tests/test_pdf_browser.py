"""Exercise real in-browser PDF parsing, editing, and text extraction with a deterministic test gateway."""
import io
import os

import pytest
from pydantic import SecretStr
from test_auth_rbac import PASSWORD,patch_user,register
from test_review_resume_browser import url as url

from app import llm

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires Chrome and a production bundle")
pw = pytest.importorskip("playwright.sync_api")
pdf = pytest.importorskip("pypdf")
canvas = pytest.importorskip("reportlab.pdfgen.canvas")


def document(*, blank=False):
    stream=io.BytesIO()
    c=canvas.Canvas(stream,pagesize=(500,600))
    c.setFillColorRGB(.1,.25,.47)
    c.rect(24,480,452,90,stroke=0,fill=1)
    if not blank:
        c.setFillColorRGB(1,1,1)
        c.setFont("Helvetica-Bold",22)
        c.drawString(38,525,"Look at the night sky")
        c.setFillColorRGB(0,0,0)
        c.setFont("Helvetica",12)
        c.drawString(38,436,"Wait for your eyes to adjust.")
        c.drawString(38,302,"2026-12-12")
        c.showPage()
        c.drawString(38,525,"This page should remain unchanged.")
    c.showPage()
    c.save()
    return stream.getvalue()


def upload(page,blob):
    page.locator('input[type=file][accept*="pdf"]').set_input_files({"name":"sky.pdf","mimeType":"application/pdf","buffer":blob})


def test_pdf_upload_translation_review_and_export(client,url,settings,admin_credentials,monkeypatch):
    calls=[]
    settings.LLM_API_KEY=SecretStr("test-key")
    async def translate(segments,target_lang,*,context,style):
        calls.append((segments,target_lang,context,style))
        return ["仰望夜空","等待眼睛适应光线。"]
    monkeypatch.setattr(llm,"translate_document",translate)
    with pw.sync_playwright() as api,api.chromium.launch(channel="chrome") as browser:
        page=browser.new_page(viewport={"width":1340,"height":900})
        page.set_default_timeout(8500)
        errors=[]
        posts=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:posts.append(r) if r.method=="POST" else None)
        assert page.request.post(url+"/api/auth/login",data=admin_credentials).ok
        page.goto(url+"/#workbench")
        page.get_by_role("button",name="PDF 翻译").click()
        upload(page,document())
        page.get_by_role("img",name="PDF 第 1 页").wait_for()
        assert not calls and not posts
        page.get_by_label("翻译页码").fill("1")
        page.get_by_role("button",name="开始翻译 PDF").click()
        field=page.get_by_label("第 1 页第 1 段译文")
        pw.expect(field).to_have_value("仰望夜空")
        assert len(calls)==1 and calls[0][0]==["Look at the night sky","Wait for your eyes to adjust."]
        assert calls[0][1]=="zh" and len(posts)==1
        assert "sky.pdf" not in posts[0].post_data and "remain unchanged" not in posts[0].post_data
        field.fill("一起看星星")
        page.get_by_role("button",name="译文预览").click()
        page.locator(".pdf-sheet[data-translated=true]").wait_for()
        for width in (320,390,768,1250):
            page.set_viewport_size({"width":width,"height":850})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),width
        with page.expect_download() as download:
            page.get_by_role("button",name="导出译文 PDF").click()
        reader=pdf.PdfReader(download.value.path())
        assert len(reader.pages)==2
        first=reader.pages[0].extract_text()
        assert "一起看星星" in first and "等待眼睛适应光线。" in first and "2026-12-12" in first
        assert "Look at the night sky" not in first and "Wait for your" not in first
        assert "This page should remain unchanged." in reader.pages[1].extract_text()
        assert len(calls)==1 and not errors
        assert client.get("/api/ai/history").json()["total"]==0


def test_manual_translation_error_states_and_no_charges(client,url,admin_credentials):
    with pw.sync_playwright() as api,api.chromium.launch(channel="chrome") as browser:
        page=browser.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(8000)
        assert page.request.post(url+"/api/auth/login",data=admin_credentials).ok
        page.goto(url+"/#workbench?tab=pdf")
        upload(page,b"invalid")
        pw.expect(page.get_by_role("alert")).to_contain_text("PDF")
        upload(page,document(blank=True))
        pw.expect(page.locator(".pdf-lab")).to_contain_text("没有可替换的文字")
        upload(page,document())
        page.get_by_label("PDF 目标语言").select_option("ja")
        field=page.get_by_label("第 1 页第 1 段译文")
        field.fill("星"*600)
        page.get_by_role("button",name="导出译文 PDF").click()
        pw.expect(page.locator(".pdf-lab")).to_contain_text("放不下",timeout=12000)
        field.fill("星空を見よう")
        with page.expect_download() as download:
            page.get_by_role("button",name="导出译文 PDF").click()
        text=pdf.PdfReader(download.value.path()).pages[0].extract_text()
        assert "星空を見よう" in text and "Wait for your eyes" in text
        assert client.get("/api/auth/me").json()["ai_used_today"]==0


def test_pdf_requires_text_translation_permission(client,url):
    _,user=register(client.app,"18217778613")
    patch_user(client,user,permissions_override=["ai.correct"])
    with pw.sync_playwright() as api,api.chromium.launch(channel="chrome") as browser:
        page=browser.new_page()
        assert page.request.post(url+"/api/auth/login",data={"phone":user["phone"],"password":PASSWORD}).ok
        page.goto(url+"/#workbench?tab=pdf")
        page.get_by_role("button",name="表达纠错",exact=True).wait_for()
        assert not page.get_by_role("button",name="PDF 翻译").count()
        assert not page.locator(".pdf-lab").count()
