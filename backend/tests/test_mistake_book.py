"""The mistake list reflects real 'again' ratings, irrespective of the FSRS review state."""

from datetime import datetime, timedelta, UTC

from app.auth import study_day_start
from app.db import connect, utc_timestamp
from test_auth_rbac import register, patch_user
from test_learning_features import add_word, set_state

API = "/api/review/mistakes"


def test_first_miss_is_recorded_and_manual_mastery_survives_refresh(client):
    word = client.get("/api/review/queue?limit=1").json()[0]

    def grade(rating):
        client.post("/api/review/submit", json={"word_id": word["id"], "rating": rating}).raise_for_status()

    grade(1)
    assert client.get(API).json()["total"] == 1
    grade(3)
    grade(1)
    data = client.get(API, params={"scope": "recent"}).json()
    assert data["items"][0]["wrong_count"] == 2 and data["items"][0]["last_wrong_at"]
    assert client.get(API, params={"scope": "due"}).json()["total"] == 0
    assert client.get("/api/review/analytics").json()["totals"]["total_mistakes"] == 1
    client.post("/api/review/master", json={"word_id": word["id"]}).raise_for_status()
    assert client.get(API).json()["total"] == 0
    assert client.get("/api/review/analytics").json()["totals"]["total_mistakes"] == 0
    assert client.get("/api/review/stats").json()["today_reviewed"] == 3


def test_mistakes_filter_dates_owner_and_search_without_leaking_other_words(client):
    other, profile = register(client.app, "18217778283")
    patch_user(client, profile, permissions_override=["review.use"])
    owner = client.get("/api/auth/me").json()["id"]
    word = add_word("紙飛行機", lang="ja", reading="かみひこうき")
    old = add_word("paper airplane")
    start = study_day_start(datetime.now(UTC)) - timedelta(days=6)
    for user, key, delta in [(owner, word, 0), (owner, old, -1), (profile["id"], old, 1)]:
        set_state(user, key, due=start)
        with connect() as db:
            db.execute(
                "INSERT INTO user_review_logs(user_id,word_id,rating,reviewed_at) VALUES (?,?,1,?)",
                (user, key, utc_timestamp(start + timedelta(microseconds=delta))),
            )

    def ids(**params):
        return [w["id"] for w in client.get(API, params=params).json()["items"]]

    assert ids(scope="recent") == [word]
    assert set(ids(scope="due")) == {word, old}
    assert ids(q="かみ") == [word]
    assert ids(q="AIRPLANE") == [old]
    assert ids(q="紙", lang="en") == []
    assert ids(q="%") == []
    assert other.get(API, params={"expected_user_id": owner}).status_code == 409
    assert [w["id"] for w in other.get(API).json()["items"]] == [old]
    assert client.get(API, params={"scope": "invalid"}).status_code == 422


def test_old_lapses_are_counted_without_rewriting_the_memory_model(client):
    user = client.get("/api/auth/me").json()
    key = add_word("legacy")
    set_state(user["id"], key, lapses=5)
    assert client.get(API).json()["items"][0]["wrong_count"] == 5
    assert client.get(API, params={"scope": "recent"}).json()["total"] == 0
    client.post("/api/review/master", json={"word_id": key}).raise_for_status()
    assert client.get(API).json()["total"] == 0
    assert client.get("/api/words/" + str(key)).json()["review_state"]["lapses"] == 5
