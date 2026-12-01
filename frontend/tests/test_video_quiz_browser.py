"""Runs the built frontend and a real temporary backend with the two shipped anime packs."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def video_site(tmp_path_factory):
    assert (ROOT / "frontend/dist/index.html").exists(), "Build the production frontend first"
    python = os.getenv("KOTOBIT_BACKEND_PYTHON", sys.executable)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "DATA_DIR": str(tmp_path_factory.mktemp("video-quiz")),
           "ADMIN_PHONE":"18217778914","ADMIN_PASSWORD":"local-quiz-password", "COOKIE_SECURE":"false"}
    script = """
import json
from app.config import get_settings
from app.db import connect, init_db, seed_if_empty
from app.pack_archive import import_zip_pack
from app.packs import import_pack_dict
init_db()
seed_if_empty()
with connect() as db:
    with open('packs/anime-kosys.zip','rb') as src:
        import_zip_pack(db,src,get_settings().DATA_DIR,keep_existing_words=True)
    with open('packs/anime-taro-train.zip','rb') as src:
        import_zip_pack(db,src,get_settings().DATA_DIR,keep_existing_words=True)
    pack=json.load(open('packs/anime_seitokai_ana_pack.json'))
    import_pack_dict(db,pack,keep_existing_words=True)
    cue=pack['deck']['meta']['official_videos'][0]['cues'][0]['word']
    uid=db.execute("SELECT id FROM users WHERE role_id='admin'").fetchone()[0]
    db.execute("INSERT INTO user_review_states(user_id,word_id,state,stability,due_at) SELECT ?, id,2,40,'2099-01-01' FROM words WHERE text NOT IN (?,?,?)",
               (uid,'おはようございます',cue,'汽車'))
"""
    subprocess.run([python, "-c", script], env=env, cwd=ROOT, check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with subprocess.Popen([python, "-m", "uvicorn", "app.main:app","--host","127.0.0.1","--port",str(port)],
                          cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
        try:
            for _ in range(100):
                try:
                    with urlopen(url + "/api/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail("Temporary backend did not start")
            yield url
        finally:
            server.terminate()


@pytest.mark.parametrize("deck", ["anime-kosys","anime-seitokai-ana"])
def test_video_choice_review_uses_its_own_work_and_persists_one_rating(video_site, deck):
    remote = []
    submissions = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width":390,"height":830})
        def embed(route):
            remote.append(route.request.url)
            route.fulfill(content_type="text/html", body="<p>Fixture for third-party player</p>")
        def record(route):
            submissions.append(route.request.post_data_json)
            response = route.fetch()
            if len(submissions) == 1:
                route.abort("internetdisconnected")
            else:
                route.fulfill(response=response)
        page.route("https://www.youtube-nocookie.com/**", embed)
        page.route("**/api/review/submit", record)
        page.route("**/api/tts", lambda route: route.fulfill(status=503, json={"detail":"Offline"}))
        page.set_default_timeout(7000)
        missed_media = []
        def first_media_failure(route):
            if not missed_media:
                missed_media.append(route.request.url)
                route.abort("failed")
            else:
                route.continue_()
        if deck == "anime-kosys":
            page.route("**/media/clips/anime-kosys/**/*.mp4", first_media_failure)
        page.goto(video_site + ("/#vocab?deck=anime-kosys" if deck == "anime-kosys" else "/#review"))
        page.locator("#auth-phone").fill("18217778914")
        page.locator("input[type=password]").fill("local-quiz-password")
        page.get_by_role("button",name="登录 Kotobit").click()
        if deck == "anime-kosys":
            page.get_by_role("link",name="看片选义").click()
            expect(page.locator(".launchpad-filters select")).to_have_value(deck)
            expect(page.locator(".mode-card").filter(has_text="看片选义")).to_have_attribute("aria-pressed","true")
        else:
            page.locator(".launchpad-filters select").select_option(deck)
            page.locator(".mode-card").filter(has_text="看片选义").click()
        with page.expect_response(lambda resp: "/api/review/quiz?" in resp.url) as received:
            page.locator(".launch-btn").click()
        card, = received.value.json()
        stage = page.locator(".practice-shell")
        expect(stage.locator(".quiz-video h2")).to_have_text(card["text"])
        expect(stage.locator(".compact-example")).to_have_count(0)
        assert remote == []
        if deck == "anime-kosys":
            video = stage.locator("video")
            assert video.get_attribute("src").startswith("/media/clips/anime-kosys/")
            assert video.get_attribute("preload") == "none"
            video.evaluate("v => v.play().catch(() => {})")
            stage.get_by_role("button",name="重试视频").click()
            page.wait_for_function("document.querySelector('.quiz-video video').videoWidth > 0")
            stage.get_by_text("素材来源").click()
            expect(stage.locator(".scene-credit")).to_contain_text("OPAP-JP")
        else:
            expect(stage.locator(".quiz-video")).to_contain_text("学生会也有洞")
            stage.get_by_role("button",name="播放原片片段").click()
            frame = stage.locator("iframe")
            expect(frame).to_have_count(1)
            assert "start=" in frame.get_attribute("src") and "end=" in frame.get_attribute("src")
            assert "t=" in stage.get_by_role("link",name="在 YouTube 观看").get_attribute("href")
            stage.get_by_role("button",name="改用词卡").click()
            expect(frame).to_have_count(0)
        correct = stage.locator(".choice-btn").filter(has_text=card["meaning_zh"])
        stage.locator(".choice-btn").filter(has_not_text=card["meaning_zh"]).first.click()
        expect(stage.get_by_role("button",name="重试",exact=True)).to_be_visible()
        expect(stage.locator(".choice-btn")).to_have_count(4)
        stage.get_by_role("button",name="重试",exact=True).click()
        expect(stage.locator(".compact-example")).to_contain_text(card["examples"][0]["translation_zh"])
        stage.get_by_role("button",name="下一题").click()
        expect(stage.locator(".hud-badges")).to_contain_text("错题回炉")
        correct.click()
        stage.get_by_role("button",name="完成本轮").click()
        expect(stage.locator("h2")).to_have_text("太棒了！本轮 1 词训练完成")
        assert len(submissions)==2 and submissions[0]==submissions[1]
        browser.close()


def test_silent_animation_labels_its_narration_and_plan_keeps_normal_questions(video_site):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.goto(video_site + "/#review?mode=video&deck=anime-taro-train")
        page.locator("#auth-phone").fill("18217778914")
        page.locator("input[type=password]").fill("local-quiz-password")
        page.get_by_role("button",name="登录 Kotobit").click()
        page.get_by_role("button",name="开始看片选义").click()
        stage = page.locator(".practice-shell")
        expect(stage.locator(".quiz-video")).to_contain_text("合成旁白")
        stage.get_by_role("button", name="退出", exact=True).click()
        with page.expect_response(lambda response: "/api/review/quiz?" in response.url) as received:
            page.locator(".study-plan-card button").filter(has_text="今日计划").last.click()
        assert "daily_plan=true" in received.value.url and "video_only" not in received.value.url
        expect(page.locator(".quiz-video")).to_have_count(0)
        browser.close()
