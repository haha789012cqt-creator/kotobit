import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_workbench_browser import URL, browser, expect


def test_local_playback_tracks_cues_and_only_analyzes_the_chosen_line(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3500)
    calls = []
    word = {"id": 91, "lang": "en", "text": "phone", "meaning_zh": "电话", "examples": [], "review_state": {"state": 0}}
    def api(route):
        req = route.request
        path = urlsplit(req.url).path
        calls.append((path, req.post_data or ""))
        data = {
            "/api/auth/me": {"id": 3, "role_id": "user", "permissions": ["vocab.read"]},
            "/api/health": {}, "/api/tts/voices": {}, "/api/decks": [],
            "/api/words": {"items": [], "total": 0}, "/api/words/lookup": {"word": word, "candidates": [], "in_saved_deck": False},
            "/api/words/91/save": {"saved": True}, "/api/nlp/analyze": {"tokens": []},
        }
        route.fulfill(json=data.get(path, {}))
    page.route("**/api/**", api)
    clip = Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4"
    test_captions = "1\r\n00:00:00,000 --> 00:00:01,800\r\nNeverSendThis\r\n\r\n2\r\n00:00:02,000 --> 00:00:03,200\r\nphone\r\n\r\n3\r\n00:00:03,500 --> 00:00:05,000\r\n<img src=/should-never-load>"
    requested = []
    page.on("request", lambda req: requested.append(req.url))
    page.add_init_script("window.revoked = []; const revoke = URL.revokeObjectURL.bind(URL); URL.revokeObjectURL = url => {window.revoked.push(url); revoke(url)}")
    try:
        page.goto(URL + "/#vocab")
        page.get_by_role("button", name="本地视频学词", exact=True).click()
        panel = page.get_by_role("region", name="本地视频学词")
        panel.get_by_label("本地视频文件").set_input_files(clip)
        panel.get_by_label("字幕语言").select_option("en")
        panel.get_by_label("本地字幕文件").set_input_files({"name": "private.srt", "mimeType": "text/plain", "buffer": test_captions.encode("utf-8-sig")})
        video = panel.locator("video")
        page.wait_for_function("document.querySelector('.local-video-study video')?.readyState >= 1")
        assert video.evaluate("v => v.currentSrc.startsWith('blob:') && v.duration > 5")
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().width <= 390")
        page.wait_for_function("document.querySelector('.local-video-study video')?.textTracks[0]?.cues?.length === 3")
        assert video.locator("track").get_attribute("src").startswith("blob:")
        expect(panel.get_by_text("NeverSendThis", exact=True)).to_be_visible()
        panel.get_by_role("button", name="下一句").click()
        expect(panel.get_by_text("phone", exact=True)).to_be_visible()
        loop = panel.get_by_role("button", name="循环本句")
        loop.click()
        video.evaluate("v => { v.currentTime = 3.1; return v.play(); }")
        page.wait_for_function("const v=document.querySelector('.local-video-study video'); v && v.currentTime >= 2 && v.currentTime < 2.6 && !v.paused")
        assert not any(path == "/api/nlp/analyze" for path, _ in calls)
        panel.get_by_role("button", name="查读本句").click()
        assert video.evaluate("v => v.paused")
        panel.get_by_role("button", name="朗读并查询 phone").click()
        drawer = page.get_by_role("dialog", name="点词查词典")
        expect(drawer).to_contain_text("电话")
        drawer.get_by_role("button", name="收入生词本").click()
        expect(drawer.get_by_role("button", name="已在生词本")).to_be_visible()
        drawer.get_by_role("button", name="关闭词典").click()
        panel.get_by_role("button", name="下一句").click()
        expect(panel.get_by_text("<img src=/should-never-load>", exact=True)).to_be_visible()
        assert not any("NeverSendThis" in body or "should-never-load" in body or "private.srt" in body for _, body in calls)
        assert not any("should-never-load" in url for url in requested)
        old = video.evaluate("v => v.currentSrc")
        panel.get_by_label("本地视频文件").set_input_files(clip)
        page.wait_for_function("old => window.revoked.includes(old)", arg=old)
        expect(panel.get_by_text("NeverSendThis", exact=True)).to_have_count(0)
        panel.get_by_role("button", name="关闭本地学习").click()
        expect(panel).to_have_count(0)
        assert page.evaluate("window.revoked.length >= 3")
    finally:
        page.close()


def test_unsupported_video_and_invalid_encoding_allow_file_reselection(browser):
    page = browser.new_page()
    page.route("**/api/**", lambda r: r.fulfill(json={
        "/api/auth/me": {"id": 3, "role_id": "user", "permissions": ["vocab.read"]},
        "/api/decks": [], "/api/words": {"items": [], "total": 0}
    }.get(urlsplit(r.request.url).path, {})))
    try:
        page.goto(URL + "/#vocab")
        page.get_by_role("button", name="本地视频学词", exact=True).click()
        panel = page.get_by_role("region", name="本地视频学词")
        panel.get_by_label("本地视频文件").set_input_files({"name": "invalid.mp4", "mimeType": "video/mp4", "buffer": b"invalid"})
        expect(panel.get_by_role("alert")).to_contain_text("无法解码")
        panel.get_by_label("本地视频文件").set_input_files(Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4")
        expect(panel.get_by_role("alert")).to_have_count(0)
        panel.get_by_label("本地字幕文件").set_input_files({"name": "invalid.srt", "mimeType": "text/plain", "buffer": bytes([0xff, 0xee])})
        expect(panel.get_by_role("alert")).to_contain_text("UTF")
        panel.get_by_label("本地字幕文件").set_input_files({"name": "ok.vtt", "mimeType": "text/vtt",
            "buffer": "WEBVTT\n\n00:00.000 --> 00:01.500\nお電話です。".encode("utf-16")})
        expect(panel.get_by_text("お電話です。", exact=True)).to_be_visible()
        expect(panel.get_by_role("alert")).to_have_count(0)
        page.get_by_role("link", name="阅读理解").first.click()
        expect(panel).to_have_count(0)
    finally:
        page.close()


def test_local_webm_can_jump_to_an_arbitrary_cue_and_show_overlaps(browser, tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is required to generate the WebM fixture")
    mp4 = Path(__file__).parents[1] / "src/assets/guest-scenes/guest-kosys-phone.mp4"
    webm = tmp_path / "local.webm"
    process = subprocess.run([ffmpeg, "-v", "error", "-i", str(mp4), "-vf", "scale=160:-2", "-c:v", "libvpx",
                              "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus", str(webm)],
                             capture_output=True, text=True, timeout=30)
    if "Unknown encoder" in process.stderr:
        pytest.skip("FFmpeg needs VP8 and Opus encoders")
    assert process.returncode == 0, process.stderr
    page = browser.new_page()
    page.route("**/api/**", lambda r: r.fulfill(json={
        "/api/auth/me": {"id": 4, "role_id": "user", "permissions": ["vocab.read"]},
        "/api/decks": [], "/api/words": {"items": [], "total": 0}
    }.get(urlsplit(r.request.url).path, {})))
    try:
        page.goto(URL + "/#vocab")
        page.get_by_role("button", name="本地视频学词", exact=True).click()
        panel = page.get_by_role("region", name="本地视频学词")
        captions = "WEBVTT\n\n00:00.000 --> 00:03.000\nFirst line\n\n00:01.000 --> 00:02.000\nSecond line\n\n00:04.000 --> 00:05.000\nThird line"
        panel.get_by_label("本地字幕文件").set_input_files({"name": "ok.vtt", "mimeType": "text/vtt", "buffer": captions.encode()})
        panel.get_by_label("本地视频文件").set_input_files(webm)
        video = panel.locator("video")
        expect(panel.get_by_text("First line", exact=True)).to_be_visible()
        video.evaluate("v => { v.currentTime = 1.25; }")
        expect(panel.get_by_text("Second line", exact=True)).to_be_visible()
        panel.get_by_role("button", name="First line", exact=True).click()
        expect(panel.get_by_role("button", name="Second line", exact=True)).to_be_visible()
        panel.get_by_role("spinbutton", name="字幕序号").fill("3")
        panel.get_by_role("button", name="跳转", exact=True).click()
        expect(panel.get_by_text("Third line", exact=True)).to_be_visible()
        assert 3.99 <= video.evaluate("v => v.currentTime") <= 4.01
    finally:
        page.close()
