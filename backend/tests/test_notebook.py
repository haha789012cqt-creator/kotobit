"""Public vocabulary can have independent personal notes without altering shared content."""

from concurrent.futures import ThreadPoolExecutor
from app.db import connect, init_db
from test_auth_rbac import register, patch_user
from test_learning_features import add_word

API = "/api/review/notes"


def test_personal_note_visibility_clear_and_retry(client):
    word = client.get("/api/review/queue?limit=1").json()[0]
    owner = client.get("/api/auth/me").json()["id"]
    path = f"{API}/{word['id']}"
    blank = client.get(path)
    assert blank.status_code == 200
    assert blank.json()["note"] == {"text": "", "version": 0, "updated_at": None}
    text = "先看语境，再猜词义。\n只给自己的提示"
    body = {"text": text, "version": 0, "expected_user_id": owner}
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.put(path, json=body), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert results[0].json() == results[1].json()
    assert results[0].json()["version"] == 1
    init_db()
    assert client.get(path).json()["note"]["text"] == text
    assert text not in client.get("/api/words/" + str(word["id"])).text
    assert client.post(API + "/search", json={"q": "自己的提示"}).json()["total"] == 1
    assert client.post(API + "/search", json={"q": "%"}).json()["total"] == 0
    assert client.get("/api/review/stats").json()["today_reviewed"] == 0
    stale = client.put(path, json=body | {"text": "another tab"})
    assert stale.status_code == 409 and text not in stale.text
    assert client.put(path, json=body | {"text": "   ", "version": 1}).json()["version"] == 2
    assert client.get(API).json()["total"] == 0
    assert client.put(path, json=body).status_code == 409


def test_note_permissions_and_cross_account_checks(client):
    admin = client.get("/api/auth/me").json()["id"]
    session, other = register(client.app, "18217778284")
    key = add_word("my-private-word", owner_id=admin)
    public = add_word("public-sample")
    payload = {"expected_user_id": admin, "text": "only for me", "version": 0}
    assert session.get(API).status_code == 403
    patch_user(client, other, permissions_override=["review.use", "vocab.read"])
    assert client.put(f"{API}/{public}", json=payload).is_success
    assert session.get(f"{API}/{public}").json()["note"]["text"] == ""
    assert session.get(API).json()["total"] == 0
    assert session.get(API, params={"expected_user_id": admin}).status_code == 409
    assert session.get(f"{API}/{public}", params={"expected_user_id": admin}).status_code == 409
    assert session.put(f"{API}/{public}", json=payload).status_code == 409
    assert session.get(f"{API}/{key}").status_code == 404
    assert session.put(f"{API}/{key}", json=payload | {"expected_user_id": other["id"]}).status_code == 404
    assert client.put(f"{API}/{key}", json=payload | {"text": "x" * 1001}).status_code == 422
    assert client.put(f"{API}/{key}", json=payload).is_success
    with connect() as db:
        db.execute("DELETE FROM words WHERE id=?", (key,))
    assert client.get(API).json()["total"] == 1


def test_history_and_note_search_are_per_word_and_account(client):
    owner = client.get("/api/auth/me").json()["id"]
    keys = [add_word("visibility"), add_word("視界", lang="ja", reading="しかい")]
    for key in keys:
        client.put(
            f"{API}/{key}", json={"expected_user_id": owner, "text": "test", "version": 0}
        ).raise_for_status()
    for rating in (1, 3, 2, 4, 1):
        client.post("/api/review/submit", json={"word_id": keys[0], "rating": rating}).raise_for_status()
    history = client.get(f"{API}/{keys[0]}").json()
    assert [event["rating"] for event in history["reviews"]] == [1, 4, 2, 3, 1]
    assert history["total"] == 5 and history["wrong"] == 2 and history["due_at"]
    assert client.get(f"{API}/{keys[1]}").json()["reviews"] == []
    assert client.post(API + "/search", json={"q": "しか", "lang": "ja"}).json()["total"] == 1
    assert client.post(API + "/search", json={"q": "VISIB", "lang": "en"}).json()["items"][0]["id"] == keys[0]
    assert client.get(API, params={"limit": 1, "offset": 1}).json()["items"][0]["id"] == keys[0]


def test_notebook_reports_an_overdue_review_with_server_time(client):
    from datetime import datetime, timedelta, UTC
    from test_learning_features import set_state

    key = add_word("overdue")
    owner = client.get("/api/auth/me").json()["id"]
    set_state(owner, key, due=datetime.now(UTC) - timedelta(hours=2))
    result = client.get(f"{API}/{key}")
    assert result.json()["due_now"] is True
    assert "no-store" in result.headers["cache-control"]
    client.post("/api/review/master", json={"word_id": key}).raise_for_status()
    updated = client.get(f"{API}/{key}").json()
    assert updated["marked"] and not updated["due_now"]
