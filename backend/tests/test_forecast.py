import os
from datetime import UTC, datetime, timedelta

import pytest
from app.auth import study_day_start
from app.routers import review
from test_auth_rbac import register
from test_learning_features import add_word, set_state
from test_review_resume_browser import url as url

NOW = datetime(2026, 12, 31, 15, 45, tzinfo=UTC)
JOURNAL = "/api/review/journal"
QUIZ = "/api/review/quiz"


@pytest.fixture
def clock(monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(review, "datetime", Frozen)


def test_seven_day_forecast_splits_overdue_and_later_today_and_refreshes_on_time(clock, client):
    tomorrow = study_day_start(NOW) + timedelta(days=1)
    owner = client.get("/api/auth/me").json()["id"]
    times = [
        NOW - timedelta(days=2),
        NOW,
        NOW + timedelta(minutes=4),
        tomorrow - timedelta(microseconds=1),
        tomorrow,
        tomorrow + timedelta(days=5),
        tomorrow + timedelta(days=6),
    ]
    for i, t in enumerate(times):
        set_state(owner, add_word(f"date{i}", lang="en" if i % 2 == 0 else "ja"), due=t)
    home = client.get(JOURNAL).json()
    assert home["expires_in"] == 240
    forecast = home["forecast"]
    assert forecast["due_now"] == 2
    assert [day["en"] + day["ja"] for day in forecast["days"]] == [4, 1, 0, 0, 0, 0, 1]
    assert forecast["days"][1] == {"day": "2027-01-01", "en": 1, "ja": 0}
    assert datetime.fromisoformat(forecast["next_due_at"]) == times[2]


def test_book_scope_and_privacy(clock, client):
    user = client.get("/api/auth/me").json()
    _, other = register(client.app, "18217778277")
    book = user["personal_deck_id"]
    inside = add_word("agenda", deck_id=book, owner_id=user["id"])
    outside = add_word("bell")
    private = add_word("not-my-term", owner_id=other["id"])
    set_state(user["id"], inside, due=NOW)
    set_state(user["id"], outside, due=NOW)
    set_state(user["id"], private, due=NOW)
    set_state(other["id"], inside, due=NOW)
    set_state(user["id"], add_word("new-item"), state=0, due=NOW)
    client.patch("/api/review/plan", json={"active_deck_id": book}).raise_for_status()
    home = client.get(JOURNAL).json()
    assert home["forecast"]["due_now"] == 2 and home["book_forecast"]["due_now"] == 1
    assert home["book_forecast"]["next_due_at"] is None
    assert {w["id"] for w in client.get(QUIZ, params={"due_only": True}).json()} == {inside, outside}
    assert [w["id"] for w in client.get(QUIZ, params={"due_only": True, "deck_id": book}).json()] == [inside]


def test_due_practice_does_not_top_up_with_new_terms_or_skip_ahead(clock, client):
    assert client.get(QUIZ, params={"due_only": True}).json() == []
    owner = client.get("/api/auth/me").json()["id"]
    soon = add_word("soon")
    set_state(owner, soon, due=NOW + timedelta(seconds=10))
    assert client.get(QUIZ, params={"due_only": True}).json() == []
    for other in (
        {"word_ids": str(soon)},
        {"daily_plan": True},
        {"resume": True},
        {"video_only": True, "deck_id": "test"},
    ):
        assert client.get(QUIZ, params={"due_only": True, **other}).status_code == 422


@pytest.mark.skipif(os.getenv("KOTOBIT_BROWSER_TESTS") != "1", reason="Requires built frontend and Chrome")
def test_forecast_updates_an_open_home_and_resumes_due_only_without_new_words(client, url, admin_credentials):
    pw = pytest.importorskip("playwright.sync_api")
    owner = client.get("/api/auth/me").json()["id"]
    book = client.get("/api/auth/me").json()["personal_deck_id"]
    word = add_word("lighthouse", deck_id=book, owner_id=owner)
    client.patch("/api/review/plan", json={"active_deck_id": book}).raise_for_status()
    set_state(owner, add_word("outside"), due=datetime.now(UTC) - timedelta(days=1))
    with pw.sync_playwright() as api, api.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(viewport={"width": 320, "height": 765})
        page.set_default_timeout(3500)
        assert page.request.post(url + "/api/auth/login", data=admin_credentials).ok
        set_state(owner, word, due=datetime.now(UTC) + timedelta(seconds=3))
        page.goto(url + "/#today")
        page.get_by_role("button", name="复习日历").click()
        dialog = page.get_by_role("dialog", name="复习日历")
        pw.expect(dialog.locator(".schedule-days button")).to_have_count(7)
        pw.expect(dialog).to_contain_text("现在可复习 0 词", timeout=1800)
        dialog.locator(".schedule-days button").nth(1).click()
        pw.expect(dialog.locator(".schedule-info")).to_contain_text("明天")
        dialog.locator(".schedule-days button").first.click()
        pw.expect(dialog).to_contain_text("现在可复习 1 词", timeout=7000)
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
        dialog.get_by_role("button", name="全部词库").click()
        pw.expect(dialog).to_contain_text("现在可复习 2 词")
        dialog.get_by_role("button", name="主攻词书").click()
        dialog.get_by_role("button", name="只复习到期词").click()
        pw.expect(page.locator(".flashcard-headword")).to_contain_text("lighthouse")
        pw.expect(page.locator(".hud-progress progress")).to_have_attribute("max", "1")
        page.goto(url + "/#today")
        page.get_by_role("button", name="复习日历").click()
        dialog.get_by_role("button", name="继续上次练习").click()
        pw.expect(page.locator(".flashcard-headword")).to_contain_text("lighthouse")
        page.route("**/api/tts", lambda route: route.fulfill(status=403, json={}))
        page.get_by_role("button", name="翻看答案").click()
        page.locator(".rating.rate-3").click()
        page.get_by_role("button", name="再来一轮").click()
        pw.expect(page.locator(".practice-shell")).to_contain_text("目前已没有到期词")
