"""A real temporary SQLite/FastAPI instance and mobile Chrome; only the return packet is lost."""
import os

import pytest

from app.config import PROJECT_DIR
from app.db import connect
from app.import_reading import _read_passages, _upsert_passage
from test_auth_rbac import PASSWORD, patch_user, register
from test_review_resume_browser import url

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built frontend and Chrome")


@pytest.fixture
def lesson(client):
    owner = client.get("/api/auth/me").json()["id"]
    original = _read_passages(PROJECT_DIR / "packs/curated_reading_passages.json")[0]
    with connect() as db:
        word = db.execute("SELECT id,text FROM words WHERE lang=? AND owner_user_id IS NULL ORDER BY id LIMIT 1",
                          (original.lang,)).fetchone()
        item = original.model_copy(update={"slug":"word-rating-fixture", "deck_id":None, "target_words":[word["text"]]})
        assert _upsert_passage(db, owner, item) == 1
        passage = db.execute("SELECT id FROM reading_passages WHERE slug=?", (item.slug,)).fetchone()[0]
    return passage, word["id"]


@pytest.mark.parametrize("commit_first", [True, False])
def test_lost_rating_survives_refresh_and_account_switch_without_a_second_log(client, url, admin_credentials, lesson, commit_first):
    api = pytest.importorskip("playwright.sync_api")
    owner = client.get("/api/auth/me").json()["id"]
    _, other = register(client.app,"18217778076")
    patch_user(client,other,permissions_override=["vocab.read","review.use"])
    passage, word = lesson
    posts, held = [], []
    def drop_first_ack(route):
        posts.append(route.request.post_data_json)
        if len(posts) == 1:
            if commit_first:
                response = route.fetch()
                assert response.ok, response.text()
            held.append(route)
        else:
            response = route.fetch()
            assert response.ok or response.status == 409, response.text()
            route.fulfill(response=response)
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome:
        page=chrome.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(3500)
        if not commit_first:
            page.add_init_script("""const set = Storage.prototype.setItem;
                Storage.prototype.setItem=function(k,v) {
                  if(k.startsWith('kotobit:reading-rating:')) throw Error('Restricted storage');
                  return set.call(this,k,v);
                }""")
        page.route("**/api/review/submit",drop_first_ack)
        page.route("**/api/tts",lambda r:r.fulfill(status=403,json={"detail":"Offline"}))
        assert page.context.request.post(url+"/api/auth/login",data=admin_credentials).ok
        page.goto(url+f"/#reading?lesson={passage}")
        chip=page.locator(".target-word-chip").first
        chip.get_by_role("button",name="需加强").click()
        api.expect(chip.get_by_role("status")).to_have_text("正在保存评分…")
        good=chip.get_by_role("button",name="记得")
        api.expect(good).to_be_disabled()
        api.expect(chip.get_by_role("button",name="需加强")).to_be_disabled()
        with page.expect_event("requestfailed",predicate=lambda req:req.url.endswith("/api/review/submit")):
            held.pop().abort("internetdisconnected")
        api.expect(chip.get_by_role("alert")).to_be_visible()
        page.reload()
        api.expect(chip.get_by_role("status")).to_contain_text("尚未收到确认")
        with connect() as db:
            ratings=db.execute("SELECT rating FROM user_review_logs WHERE user_id=? AND word_id=? ORDER BY id",(owner,word)).fetchall()
            assert [r["rating"] for r in ratings] == ([1] if commit_first else [])
        api.expect(good).to_be_disabled()
        api.expect(chip.get_by_role("button",name="需加强")).to_be_disabled()
        if commit_first:
            # Cookie changed in another tab; the still-open reader must never grade for that account.
            assert page.context.request.post(url+"/api/auth/logout").ok
            assert page.context.request.post(url+"/api/auth/login",data={"phone":other["phone"],"password":PASSWORD}).ok
            chip.get_by_role("button",name="重试保存").click()
            api.expect(chip.get_by_role("alert")).to_contain_text("账号已变更")
            with connect() as db:
                assert db.execute("SELECT count(*) FROM user_review_logs WHERE user_id=?", (other["id"],)).fetchone()[0] == 0
            assert page.context.request.post(url+"/api/auth/logout").ok
            assert page.context.request.post(url+"/api/auth/login",data=admin_credentials).ok
        chip.get_by_role("button",name="重试保存").click()
        api.expect(chip.get_by_role("status")).to_contain_text("已记录")
        assert len(posts) == (3 if commit_first else 2)
        assert all(payload == posts[0] for payload in posts)
        assert posts[0]["request_id"] and posts[0]["expected_user_id"]==owner
        page.reload()
        api.expect(chip.get_by_role("status")).to_contain_text("已记录")
        api.expect(chip.get_by_role("button",name="记得")).to_be_disabled()
        assert page.context.request.post(url+"/api/auth/logout").ok
        assert page.context.request.post(url+"/api/auth/login",data={"phone":other["phone"],"password":PASSWORD}).ok
        page.reload()
        chip.get_by_role("button",name="记得").click()
        api.expect(chip.get_by_role("status")).to_contain_text("已记录")
        assert posts[-1]["expected_user_id"]==other["id"] and posts[-1]["request_id"]!=posts[0]["request_id"]
    with connect() as db:
        assert [tuple(r) for r in db.execute("SELECT user_id,rating FROM user_review_logs WHERE word_id=? ORDER BY id",(word,))]==[(owner,1),(other["id"],3)]


def test_headword_actions_explain_failures_and_keep_the_last_confirmed_state(client, url, admin_credentials):
    api=pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome:
        page=chrome.new_page(viewport={"width":390,"height":844})
        page.set_default_timeout(3500)
        assert page.context.request.post(url+"/api/auth/login",data=admin_credentials).ok
        page.goto(url+"/#vocab")
        page.locator(".word-row").first.click()
        card=page.locator(".headword-card")
        errors=[]
        page.on("pageerror", lambda e: errors.append(str(e)))
        for route, label, message in [("**/api/words/*/save?expected_user_id=*","收入生词本","收藏状态尚未确认"),
                                      ("**/api/review/master","斩词标熟","熟识状态尚未确认")]:
            page.route(route,lambda r:r.fulfill(status=503,json={"detail":"Temporary service failure"}))
            card.get_by_role("button",name=label).click()
            api.expect(card.get_by_role("alert")).to_contain_text(message)
            api.expect(card.get_by_role("button",name=label)).to_be_enabled()
            page.unroute(route)
        card.get_by_role("button",name="收入生词本").click()
        api.expect(card.get_by_role("button",name="已在生词本")).to_be_visible()
        api.expect(card.get_by_role("alert")).to_have_count(0)
        assert not errors
