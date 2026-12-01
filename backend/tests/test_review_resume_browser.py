"""Opt-in mobile Chromium against the real API, temporary SQLite and production frontend bundle."""
import os
import socket
from threading import Thread
from time import monotonic, sleep

import uvicorn

import pytest

from app.config import PROJECT_DIR
from app.db import connect
from app.packs import import_pack_dict
from app.main import create_app
from app.pack_archive import import_zip_pack
from test_auth_rbac import PASSWORD, patch_user, register

pytestmark = pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built frontend and Chrome")


@pytest.fixture
def url(client):
    assert (PROJECT_DIR / "frontend/dist/index.html").is_file(), "Build the production frontend first"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        # The client fixture already started the same temporary DB and ran its migrations.
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error", lifespan="off"))
        thread = Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        deadline = monotonic() + 8
        while not server.started and thread.is_alive() and monotonic() < deadline:
            sleep(0.03)
        assert server.started
        try:
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=8)


@pytest.mark.parametrize("practice", ["拼写听写", "极简闪卡"])
def test_lost_grade_refresh_resumes_retry_without_duplicate_logs_or_private_text(client, url, admin_credentials, practice):
    browser_api = pytest.importorskip("playwright.sync_api")
    deck = "resume-fixture"
    with connect() as db:
        import_pack_dict(db, {"schema":"kotobit-pack-v1", "deck":{"id":deck,"name":"Resume fixture","lang":"en"},
            "words":[{"lang":"en","text":"referendum","meaning_zh":"公民投票"}]})
    _, info = register(client.app, "18217778086")
    patch_user(client, info, permissions_override=["vocab.read","review.use"])
    posts = []

    def lose_first_response(route):
        response = route.fetch()
        assert response.ok, response.text()
        posts.append(route.request.post_data_json)
        if len(posts) == 1:
            route.abort("internetdisconnected")
        else:
            route.fulfill(response=response)

    with browser_api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390,"height":844})
        page.route("**/api/tts", lambda route: route.fulfill(status=403, json={"detail":"Offline"}))
        page.route("**/api/review/submit", lose_first_response)
        assert page.context.request.post(url+"/api/auth/login", data=admin_credentials).ok
        page.goto(url + "/#review")
        page.locator(".compact-field select").select_option(deck)
        page.locator(".mode-card").filter(has_text=practice).click()
        page.locator(".launch-btn").click()
        if practice == "拼写听写":
            page.get_by_role("button", name="提示一字").click()
            page.locator(".type-input").fill("private-unsubmitted-draft")
            page.reload()
            page.get_by_role("button", name="继续上次练习").click()
            browser_api.expect(page.locator(".type-input")).to_have_value("r")
            assert "private-unsubmitted-draft" not in page.evaluate("JSON.stringify(localStorage)")
            page.locator(".type-input").fill("private-typed-secret")
            page.get_by_role("button", name="确认答案").click()
        else:
            page.get_by_role("button",name="翻看答案").click()
            page.locator(".rating.rate-1").click()
        browser_api.expect(page.get_by_role("button", name="重试", exact=True)).to_be_visible()
        assert len(posts) == 1
        page.reload()
        browser_api.expect(page.get_by_role("button",name="继续上次练习")).to_be_visible()
        assert "private-typed-secret" not in page.evaluate("JSON.stringify(localStorage)")
        assert page.context.request.post(url+"/api/auth/logout").ok
        assert page.context.request.post(url+"/api/auth/login", data={"phone":info["phone"],"password":PASSWORD}).ok
        page.reload()
        browser_api.expect(page.locator(".launch-btn")).to_be_visible()
        browser_api.expect(page.get_by_role("button",name="继续上次练习")).to_have_count(0)
        assert page.context.request.post(url+"/api/auth/logout").ok
        assert page.context.request.post(url+"/api/auth/login", data=admin_credentials).ok
        page.reload()
        page.get_by_role("button",name="继续上次练习").click()
        page.get_by_role("button",name="重试",exact=True).click()
        if practice == "拼写听写":
            browser_api.expect(page.locator(".practice-next-row button")).to_be_enabled()
        else:
            browser_api.expect(page.locator(".hud-badges")).to_contain_text("错题回炉")
        assert len(posts) == 2 and posts[0] == posts[1]
        page.reload()
        page.get_by_role("button",name="继续上次练习").click()
        browser_api.expect(page.locator(".hud-badges")).to_contain_text("错题回炉")
        if practice == "拼写听写":
            page.locator(".choice-btn").filter(has_text="公民投票").click()
            page.locator(".practice-next-row button").click()
        else:
            page.get_by_role("button",name="翻看答案").click()
            page.locator(".rating.rate-3").click()
        browser_api.expect(page.get_by_role("heading",name="太棒了！本轮 1 词训练完成")).to_be_visible()
        page.reload()
        browser_api.expect(page.locator(".launch-btn")).to_be_visible()
        browser_api.expect(page.get_by_role("button",name="继续上次练习")).to_have_count(0)
        expected_logs = 1 if practice == "拼写听写" else 2
        assert len({p["request_id"] for p in posts}) == expected_logs
    with connect() as db:
        assert db.execute("SELECT count(*) FROM user_review_logs WHERE word_id=?", (posts[0]["word_id"],)).fetchone()[0] == expected_logs


def test_interrupted_anime_round_keeps_its_work_and_reports_removed_word(client, settings, url, admin_credentials):
    api = pytest.importorskip("playwright.sync_api")
    with connect() as db, (PROJECT_DIR / "packs/anime-kosys.zip").open("rb") as archive:
        import_zip_pack(db, archive, settings.DATA_DIR)
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width":390, "height":844})
        page.route("**/api/tts", lambda r: r.fulfill(status=403, json={"detail":"Offline"}))
        assert page.context.request.post(url+"/api/auth/login", data=admin_credentials).ok
        page.goto(url+"/#review?mode=video&deck=anime-kosys")
        api.expect(page.locator(".mode-card.selected")).to_contain_text("看片选义")
        with page.expect_response(lambda r:"/api/review/quiz?" in r.url) as loaded:
            page.locator(".launch-btn").click()
        cards = loaded.value.json()
        stage = page.locator(".practice-shell")
        api.expect(stage.locator("video")).to_have_attribute("src",cards[0]["examples"][0]["video_url"])
        stage.locator(".choice-btn").filter(has_text=cards[0]["meaning_zh"]).click()
        api.expect(stage.locator(".practice-next-row button")).to_be_enabled()
        page.reload()
        with page.expect_response(lambda r:"/api/review/quiz?" in r.url and "resume=true" in r.url) as restored:
            page.get_by_role("button",name="继续上次练习").click()
        assert [c["id"] for c in restored.value.json()] == [c["id"] for c in cards]
        api.expect(stage.locator("video")).to_have_attribute("src",cards[1]["examples"][0]["video_url"])
        api.expect(stage.locator(".hud-progress")).to_contain_text("第 2")
        stage.get_by_role("button",name="退出",exact=True).click()
        with connect() as db:
            db.execute("DELETE FROM words WHERE id = ?", (cards[1]["id"],))
        page.get_by_role("button",name="继续上次练习").click()
        api.expect(page.get_by_role("alert")).to_contain_text("已移除")
        page.get_by_role("button",name="放弃本轮").click()
        api.expect(page.get_by_role("button",name="继续上次练习")).to_have_count(0)
        page.reload()
        api.expect(page.locator(".launch-btn")).to_be_visible()
        api.expect(page.get_by_role("button",name="继续上次练习")).to_have_count(0)
        with connect() as db:
            assert db.execute("SELECT count(*) FROM user_review_logs").fetchone()[0] == 1

def test_other_tab_discard_and_daily_plan_master_reconciliation(client, url, admin_credentials):
    api = pytest.importorskip("playwright.sync_api")
    with connect() as db:
        import_pack_dict(db, {"schema":"kotobit-pack-v1","deck":{"id":"one-day","name":"One day","lang":"en"},
                             "words":[{"lang":"en","text":"timekeeper","meaning_zh":"计时员"}]})
    assert client.patch("/api/review/plan",json={"active_deck_id":"one-day","daily_new_goal":1}).is_success
    masters = []
    def lose_master(route):
        response = route.fetch()
        assert response.ok, response.text()
        masters.append(route.request.post_data_json)
        route.abort("internetdisconnected")
    with api.sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(viewport={"width":390,"height":844})
        assert context.request.post(url+"/api/auth/login", data=admin_credentials).ok
        context.route("**/api/tts", lambda r: r.fulfill(status=403, json={"detail":"Offline"}))
        first = context.new_page()
        first.goto(url+"/#review")
        first.locator(".mode-card").filter(has_text="极简闪卡").click()
        first.locator(".launch-btn").click()
        api.expect(first.locator(".practice-hud")).to_be_visible()
        first.get_by_role("button",name="翻看答案").click()
        first.reload()
        first.get_by_role("button",name="继续上次练习").click()
        api.expect(first.locator(".rating.rate-3")).to_be_visible()
        second = context.new_page()
        second.goto(url+"/#review")
        second.get_by_role("button",name="放弃本轮").click()
        api.expect(first.locator(".launch-btn")).to_be_visible()
        api.expect(first.get_by_role("button",name="继续上次练习")).to_have_count(0)
        second.close()
        first.get_by_role("button",name="开始今日计划").click()
        first.route("**/api/review/master", lose_master)
        first.locator(".practice-hud").get_by_role("button",name="斩词").click()
        api.expect(first.get_by_role("button",name="继续上次练习")).to_be_visible()
        first.reload()
        first.get_by_role("button",name="继续上次练习").click()
        api.expect(first.get_by_role("button",name="查看今日计划")).to_be_visible()
        assert len(masters) == 1
