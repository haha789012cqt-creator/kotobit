"""The travel journal is a read-only projection of confirmed reviews."""
from datetime import UTC, datetime, timedelta

from app.auth import study_day_start
from app.db import connect, utc_timestamp
from test_arcade import Arcade
from test_auth_rbac import patch_user, register

API = "/api/review/journal"


def test_new_user_has_one_short_round_and_no_imaginary_stamps(client):
    result = client.get(API)
    assert result.status_code == 200
    home = result.json()
    assert 0 < home["expires_in"] <= 86400
    assert home["plan"] == client.get("/api/review/plan").json()
    assert home["next_count"] == 5 and home["recovery_ids"] == []
    assert home["cards"] == [] and home["card_count"] == home["streak"] == 0
    assert home["week"] == [0] * 7
    personal = client.get("/api/auth/me").json()["personal_deck_id"]
    client.patch("/api/review/plan", json={"active_deck_id": personal}).raise_for_status()
    assert client.get(API).json()["next_count"] == 0


def test_postcards_use_first_five_distinct_reviews_and_follow_active_plan(client):
    ids = [w["id"] for w in client.get("/api/review/queue?limit=8").json()]
    client.patch("/api/review/plan", json={"daily_new_goal": 7}).raise_for_status()
    for key in [ids[3], ids[3], ids[1], ids[5], ids[2]]:
        client.post("/api/review/submit", json={"word_id":key, "rating":3}).raise_for_status()
    client.post("/api/review/master", json={"word_id":ids[4]}).raise_for_status()
    result = client.get(API).json()
    assert result["week"][-1] == 4 and result["cards"] == []
    assert result["next_count"] == 3
    for key in [ids[7], ids[0]]:
        client.post("/api/review/submit", json={"word_id":key, "rating":1}).raise_for_status()
    home = client.get(API).json()
    assert home["next_count"] == 1 and home["week"][-1] == 6 and home["streak"] == 1
    assert home["cards"] == [{"day": home["study_date"], "ids": [ids[i] for i in [3,1,5,2,7]], "count":6}]
    assert client.get("/api/review/stats").json()["today_reviewed"] == 7


def test_journal_pages_at_shanghai_midnight_without_duplicates_or_future_entries(client):
    today = study_day_start(datetime.now(UTC))
    owner = client.get("/api/auth/me").json()["id"]
    ids = [word["id"] for word in client.get("/api/review/queue?limit=5").json()]
    with connect() as db:
        db.executemany("INSERT INTO user_review_logs (user_id,word_id,rating,reviewed_at) VALUES (?,?,3,?)",
                       [(owner, key, utc_timestamp(today - timedelta(days=day, microseconds=1)))
                        for day in [*range(14), -2] for key in ids])
    home = client.get(API).json()
    assert home["streak"] == home["card_count"] == 14
    assert home["week"] == [5] * 6 + [0]
    assert len(home["cards"]) == 12
    older = client.get(API, params={"before": home["cards"][-1]["day"]}).json()
    assert [c["day"] for c in older["cards"]] == [(today.date()-timedelta(days=i)).isoformat() for i in (13,14)]
    assert client.get(API, params={"before":"not-a-date"}).status_code == 422


def test_journal_is_private_and_checks_the_signed_in_learner(client, app_client):
    owner = client.get("/api/auth/me").json()["id"]
    session, other = register(client.app, "18217778241")
    assert session.get(API).status_code == 403
    patch_user(client, other, permissions_override=["review.use"])
    assert session.get(API, params={"expected_user_id":owner}).status_code == 409
    card = client.get("/api/review/queue?limit=1").json()[0]
    client.post("/api/review/submit", json={"word_id":card["id"],"rating":3}).raise_for_status()
    assert session.get(API).json()["week"] == [0] * 7
    session.post("/api/auth/logout")
    assert session.get(API).status_code == 401


def test_arcade_recovery_only_offers_due_or_fresh_words_without_changing_the_game(client, settings):
    game = Arcade(client, settings)
    game.send("stage", stage=0)
    wrong = game.answer(False)["word"]
    assert client.get(API).json()["recovery_ids"] == [wrong]
    assert client.get(API).json()["week"][-1] == 0
    client.post("/api/review/submit", json={"word_id":wrong, "rating":3}).raise_for_status()
    assert client.get(API).json()["recovery_ids"] == []
    assert client.get("/api/arcade").json()["profile"]["missed"] == [wrong]


def test_a_stale_plan_editor_cannot_change_another_learners_goals(client):
    other, profile = register(client.app, "18217778249")
    patch_user(client, profile, permissions_override=["review.use"])
    user_id = client.get("/api/auth/me").json()["id"]
    payload = {"expected_user_id":user_id, "daily_new_goal":6}
    assert other.patch("/api/review/plan", json=payload).status_code == 409
    assert other.get("/api/review/plan").json()["daily_new_goal"] == 20
    assert client.patch("/api/review/plan", json=payload).json()["daily_new_goal"] == 6
