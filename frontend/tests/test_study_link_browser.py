"""Share links in ordinary HTTP, login, history and isolated learner bookmarks."""
import os
from urllib.parse import parse_qs, urlsplit, quote

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.mark.parametrize("width", [390, 1280])
def test_shared_word_after_login_history_and_bad_links(width):
    base = os.getenv("KOTOBIT_TEST_URL", "http://127.0.0.1:5187")
    term = "生徒会 & 放課後"
    link = "#vocab?deck=anime-school&word=" + quote(term)
    person = {"id": 1, "role_id": "user", "permissions": ["vocab.read"], "daily_ai_quota": 0}
    deck = {"id": "anime-school", "name": "校园", "category": "anime", "is_public": True, "lang":"ja", "word_count":50,"meta":{}}
    auth = False
    positions = []
    def api(route):
        nonlocal auth
        u = urlsplit(route.request.url)
        q = parse_qs(u.query)
        if u.path == "/api/auth/login":
            auth = True
            return route.fulfill(json=person)
        if u.path == "/api/auth/me":
            return route.fulfill(status=200 if auth else 401, json=person if auth else {"detail":"Not authenticated"})
        if u.path.endswith("/word-position"):
            positions.append((q.get("text"), q.get("public_only")))
            if q["text"][0] not in [term, "猫"]:
                return route.fulfill(status=404, json={"detail":"Word not found"})
            n = 49 if q["text"][0] == term else 0
            return route.fulfill(json={"word_id":n+1, "position":n})
        if u.path == "/api/words":
            offset = int(q.get("offset",[0])[0])
            items = [{"id":i+1,"text":term if i==49 else "猫" if i==0 else str(i),"lang":"ja","examples":[],
                      "is_public":True,"deck_ids":[deck["id"]],"meaning_zh":"释义","review_state":{"state":0,"stability":0}}
                     for i in range(offset,min(offset+24,50))]
            return route.fulfill(json={"items":items,"total":50})
        return route.fulfill(json=({"/api/health":{"llm_configured":False},"/api/tts/voices":{"en":[],"ja":[]},
            "/api/decks":[deck,dict(deck,id="private",is_public=False,name="我的词库")]}).get(u.path,[]))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width":width,"height":850})
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:undefined});
          document.execCommand=cmd=>{window.copied=document.activeElement.value;return cmd==='copy'}""")
        page.route("**/api/**",api)
        page.goto(base + "/" + link)
        page.locator("#auth-phone").fill("18212345678")
        page.locator('input[type=password]').fill("test-password")
        page.get_by_role("button",name="登录 Kotobit").click()
        head = page.locator(".detail-stage .headword-line h2")
        expect(head).to_have_text(term)
        assert page.url.split("#")[1].startswith("vocab?deck=anime-school")
        expect(head).to_be_visible()
        page.get_by_role("button", name="复制词条链接").click()
        copied = page.evaluate("window.copied")
        assert parse_qs(urlsplit(copied).fragment.split("?")[1]) == {"deck":["anime-school"],"word":[term]}
        page.get_by_role("button", name="复制词库链接").click()
        assert page.evaluate("window.copied").endswith("#vocab?deck=anime-school")
        page.evaluate("location.hash = '#vocab?deck=anime-school&word=' + encodeURIComponent('猫')")
        expect(head).to_have_text("猫")
        page.go_back()
        expect(head).to_have_text(term)
        page.go_forward()
        expect(head).to_have_text("猫")
        before = page.evaluate("localStorage.getItem('kotobit:vocab_bookmark:u1')")
        for bad in ["#vocab?deck=private", "#vocab?deck=unknown", "#vocab?deck=anime-school&word=gone"]:
            page.evaluate("(hash) => location.hash = hash", bad)
            expect(page.get_by_role("alert").filter(has_text="学习链接")).to_be_visible()
            assert page.evaluate("localStorage.getItem('kotobit:vocab_bookmark:u1')") == before
        page.evaluate("location.hash = '#vocab?deck=anime-school'")
        expect(page.get_by_role("alert").filter(has_text="学习链接")).to_have_count(0)
        assert all(flag == ["true"] for _,flag in positions)
        page.locator('nav:visible a[href="#packs"]').first.click()
        assert page.url.endswith("#packs")
        page.go_back()
        expect(page.get_by_role("button", name="复制词库链接")).to_be_visible()
        page.evaluate("document.execCommand = () => false")
        page.get_by_role("button", name="复制词库链接").click()
        expect(page.get_by_role("textbox", name="手动复制词库链接")).to_have_value(base + "/#vocab?deck=anime-school")
        page.locator(".deck-tabs").get_by_role("button", name="我的词库", exact=False).click()
        expect(page.get_by_role("button", name="复制词库链接")).to_have_count(0)
        expect(page.get_by_role("button", name="复制词条链接")).to_have_count(0)
        browser.close()
