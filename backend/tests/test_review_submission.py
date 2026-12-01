from concurrent.futures import ThreadPoolExecutor

from app.db import connect, init_db
from test_auth_rbac import patch_user, register


def test_lost_review_response_replays_original_even_after_later_ratings(client):
    word, other = client.get("/api/review/queue?limit=2").json()
    submit = "/api/review/submit"
    payload = {"word_id": word["id"], "rating": 1, "request_id": "offline-1"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(lambda _: client.post(submit, json=payload), range(2)))
    assert all(response.status_code == 200 for response in attempts)
    first, duplicate = [response.json() for response in attempts]
    assert first == duplicate and first["reps"] == 1
    assert client.post(submit, json={**payload, "rating": 3, "request_id": "next"}).json()["reps"] == 2
    assert client.post(submit, json=payload).json() == first
    for changed in ({"rating": 3}, {"word_id": other["id"]}):
        assert client.post(submit, json={**payload, **changed}).status_code == 409
    assert client.get("/api/review/stats").json()["today_reviewed"] == 2

    learner, user = register(client.app, "18217778091")
    patch_user(client, user, permissions_override=["review.use"])
    assert learner.post(submit, json=payload).json()["reps"] == 1


def test_existing_review_logs_accept_keyed_and_legacy_requests_after_upgrade(client):
    word_id = client.get("/api/review/queue?limit=1").json()[0]["id"]
    payload = {"word_id": word_id, "rating": 3}
    submit = "/api/review/submit"
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS user_review_receipts")
    assert client.post(submit, json=payload).json()["reps"] == 1
    init_db()
    init_db()
    keyed = {**payload, "request_id": "after-upgrade"}
    assert client.post(submit, json=keyed).json()["reps"] == 2
    assert client.post(submit, json=keyed).json()["reps"] == 2
    assert client.post(submit, json=payload).json()["reps"] == 3
    for invalid in ("", "x" * 81, "two words"):
        assert client.post(submit, json={**payload, "request_id": invalid}).status_code == 422


def test_account_switched_in_another_tab_cannot_grade_or_restore_another_accounts_round(client):
    user_id = client.get("/api/auth/me").json()["id"]
    word_id = client.get("/api/review/queue?limit=1").json()[0]["id"]
    learner, other = register(client.app, "18217778087")
    patch_user(client, other, permissions_override=["review.use"])
    assert learner.get("/api/review/quiz", params={"word_ids":word_id, "resume":True, "expected_user_id":user_id}).status_code == 409
    assert learner.post("/api/review/submit", json={"word_id":word_id,"rating":1,"request_id":"same-device",
                                                    "expected_user_id":user_id}).status_code == 409
    assert learner.post("/api/review/master", json={"word_id":word_id,"expected_user_id":user_id}).status_code == 409
    assert learner.get("/api/review/stats").json()["today_reviewed"] == 0
