"""Visual contracts for the illustrated study pages using the actual bundle and a temporary account."""

import io
import os

import pytest
from test_arcade import install
from test_review_resume_browser import url as url  # noqa: PLC0414 - expose the shared pytest fixture

pytestmark = pytest.mark.skipif(
    os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Needs a built SPA and Chrome"
)


@pytest.fixture()
def page(url, settings, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    install(settings)
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome", args=["--disable-gpu"]) as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 940}, reduced_motion="reduce")
        page.set_default_timeout(8000)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        yield page


def background_url(locator, pseudo=None):
    return locator.evaluate(
        """async (node,pseudo) => {
        const img=new Image();
        img.src=getComputedStyle(node,pseudo).backgroundImage.slice(5,-2);
        await Promise.all([img.decode(),document.fonts.ready]);
        return img.src;
    }""",
        pseudo,
    )


def today_banner(page):
    hero = page.locator(".trip-hero")
    hero.wait_for()
    background_url(hero, "::before")
    return hero.screenshot()


def test_study_views_keep_shared_art_and_controls_out_of_today(page, url):
    page.goto(url + "/#today")
    original = today_banner(page)
    seen = set()
    for route in ("vocab", "review", "reading", "workbench", "packs", "admin"):
        page.goto(url + "/#" + route)
        hero = page.locator(f"main[data-room={route}] .room-heading")
        hero.wait_for()
        assert hero.count() == 1, route
        assert hero.locator("h1").count() == 1
        picture = hero.locator(".room-landscape")
        seen.add(background_url(picture))
        assert page.evaluate("getComputedStyle(document.body).backgroundImage.includes('radial-gradient')")
        assert hero.evaluate("h=>getComputedStyle(h).borderTopColor") == "rgb(23, 40, 75)"
        for width in (320, 375, 390, 600, 760, 768, 950, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 940})
            # Let the browser apply the new viewport's media queries before measuring.
            page.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done())))")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (route, width)
            assert hero.evaluate("""h=>{
                const b=h.getBoundingClientRect(), t=h.querySelector('h1').getBoundingClientRect();
                return b.bottom<=innerHeight*.44 && t.left>=b.left && t.right<=b.right && t.bottom<=b.bottom
            }"""), (route, width)
    assert len(seen) == 6
    page.goto(url + "/#today")
    page.locator(".trip-hero").wait_for()
    assert page.locator(".room-heading").count() == 0
    result = today_banner(page)
    from PIL import Image, ImageChops

    # Chrome can round a gradient channel by one level after a viewport resize.
    a, b = (Image.open(io.BytesIO(blob)).convert("RGB") for blob in (original, result))
    assert a.size == b.size
    assert max(peak for _, peak in ImageChops.difference(a, b).getextrema()) <= 1


def test_mobile_controls_and_action_states(page, url):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(url + "/#review")
    launch = page.locator(".launch-btn")
    launch.wait_for()
    assert launch.evaluate("e=>getComputedStyle(e).backgroundColor") == "rgb(255, 219, 84)"
    for label in ("顽固错题本", "我的笔记", "学习进度", "今日计划"):
        page.get_by_role("button", name=label, exact=True).click()
        assert page.locator(".practice-tabs [aria-pressed=true]").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.goto(url + "/#workbench?tab=pdf")
    page.get_by_role("button", name="试用示例 PDF").click()
    page.locator(".pdf-editor textarea").first.fill("晴朗的天空", timeout=12000)
    export = page.locator(".pdf-export:enabled")
    export.wait_for()
    export.hover()
    assert export.evaluate("e=>getComputedStyle(e).color") == "rgb(255, 255, 255)"
    page.get_by_role("button", name="文本翻译", exact=True).click()
    source = page.get_by_placeholder("在这里输入或粘贴原文…")
    source.fill("Good morning")
    assert source.evaluate("e=>getComputedStyle(e).fontSize") == "16px"
    page.goto(url + "/#admin")
    page.get_by_role("button", name="角色与权限", exact=False).click()
    save = page.get_by_role("button", name="保存角色").first
    save.wait_for()
    assert save.evaluate("e=>e.offsetHeight<=48")
    page.goto(url + "/#packs")
    page.get_by_role("button", name="新建词库").click()
    page.get_by_role("dialog").wait_for()
    page.keyboard.press("Escape")
    page.locator(".deck-card .delete-btn").first.click()
    danger = page.locator("dialog .btn.danger")
    danger.wait_for()
    assert danger.evaluate("e=>getComputedStyle(e).backgroundColor") == "rgb(182, 47, 47)"
    page.keyboard.press("Escape")
