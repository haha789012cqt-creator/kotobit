"""Delayed recall uses confirmed, visible study history and never reschedules FSRS cards."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, UTC
from uuid import uuid4

import pytest

from app.auth import study_day_start
from app.db import connect, init_db, utc_timestamp
from test_auth_rbac import register, patch_user

URL = "/api/review/beacon"


def seed(client, ages=(1, 1, 2, 3, 8, 0), lang="en"):
    words = client.get("/api/review/queue", params={"lang": lang, "limit": len(ages)}).json()
    owner = client.get("/api/auth/me").json()["id"]
    with connect() as db:
        for i, (age, w) in enumerate(zip(ages, words, strict=True)):
            when = study_day_start(datetime.now(UTC)) - timedelta(days=age)
            t = utc_timestamp(when + timedelta(seconds=i))
            db.execute(
                """INSERT INTO user_review_states
                (user_id,word_id,state,reps,last_review_at,due_at,stability)
                VALUES (?,?,2,1,?,?,3)""",
                (owner, w["id"], t, utc_timestamp(when + timedelta(days=3))),
            )
            db.execute(
                "INSERT INTO user_review_logs(user_id,word_id,rating,reviewed_at) VALUES (?,?,3,?)",
                (owner, w["id"], t),
            )
    return {w["id"]: w for w in words}


def move(client, board, action, text="", index=0, **override):
    item = board["items"][index]
    return (
        dict(
            expected_user_id=client.get("/api/auth/me").json()["id"],
            day=board["day"],
            action=action,
            word_id=item["id"],
            revision=item["revision"],
            request_id=uuid4().hex,
            answer=text,
        )
        | override
    )


def test_first_day_offers_a_separate_warmup_without_faking_delayed_recall(client):
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json()["items"] == []
    words = seed(client, (0, 0))
    board = client.get(URL).json()
    assert board["warmup"] and len(board["items"]) == 2
    reply = client.post(URL, json=move(client, board, "answer", words[board["items"][0]["id"]]["text"])).json()
    assert reply["items"][0]["result"] == "known"
    assert reply["week"][-1]["total"] == 0


def test_delayed_recall_hides_solutions_and_skips_today_and_zapped_terms(client):
    words = seed(client, (1, 2, 1, 0, 5, 3, 7, 0))
    removed = list(words)[1]
    client.post("/api/review/master", json={"word_id": removed}).raise_for_status()
    board = client.get(URL).json()
    assert not board["warmup"]
    assert len(board["items"]) == 5 and len(board["week"]) == 7
    assert all(item["answer"] is None and item["hint"] is None for item in board["items"])
    assert {item["id"] for item in board["items"]} == {list(words)[i] for i in [0, 2, 4, 5, 6]}
    assert (
        board["items"][0]["last_day"]
        == (datetime.fromisoformat(board["day"]) - timedelta(days=1)).date().isoformat()
    )
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM user_beacon").fetchone()[0] == 0


def test_retrying_the_same_answer_in_two_windows_keeps_one_first_result(client):
    words = seed(client)
    before = client.get("/api/review/stats").json()
    board = client.get(URL).json()
    first = board["items"][0]
    answer = words[first["id"]]["text"]
    payload = move(client, board, "answer", "  " + answer.upper().replace(" ", "    ") + " ")
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: client.post(URL, json=payload), range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert responses[0].json() == responses[1].json()
    result = responses[0].json()
    assert result["items"][0]["result"] == "known" and result["items"][0]["answer"]["text"] == answer
    assert result["week"][-1] == {"day": board["day"], "total": 1, "known": 1}
    assert client.post(URL, json=move(client, board, "skip")).status_code == 409
    init_db()
    assert client.get(URL).json() == result
    assert client.get("/api/review/stats").json() == before


def test_hint_and_corrections_do_not_inflate_the_unassisted_score(client):
    words = seed(client, (1, 3))
    initial = client.get(URL).json()
    word = words[initial["items"][0]["id"]]
    hint = client.post(URL, json=move(client, initial, "hint")).json()
    assert hint["items"][0]["hint"] and hint["items"][0]["answer"] is None
    assert hint["week"][-1]["total"] == 0
    assert client.post(URL, json=move(client, initial, "answer", word["text"])).status_code == 409
    assisted = client.post(URL, json=move(client, hint, "answer", word["text"])).json()
    assert assisted["items"][0]["result"] == "helped"
    guessed = client.post(URL, json=move(client, assisted, "answer", "private-unmatched-guess", 1)).json()
    assert guessed["items"][1]["result"] == "missed"
    assert "private-unmatched-guess" not in str(guessed)
    answer = guessed["items"][1]["answer"]["text"]
    fixed = client.post(URL, json=move(client, guessed, "answer", answer, 1)).json()
    assert fixed["items"][1]["fixed"] and fixed["items"][1]["result"] == "missed"
    assert fixed["week"][-1] == {"day": initial["day"], "total": 2, "known": 0}
    with connect() as db:
        assert "private-unmatched-guess" not in str(
            [tuple(row) for row in db.execute("SELECT * FROM user_beacon")]
        )


def test_access_rollover_and_deleted_words(client, monkeypatch):
    from app.routers import beacon

    words = seed(client, (1, 1, 2))
    other, account = register(client.app, "18217778272")
    assert other.get(URL).status_code == 403
    patch_user(client, account, permissions_override=["review.use", "vocab.read"])
    assert other.get(URL).json()["items"] == []
    board = client.get(URL).json()
    payload = move(client, board, "skip")
    assert other.post(URL, json=payload).status_code == 409
    assert other.get(URL, params={"expected_user_id": payload["expected_user_id"]}).status_code == 409
    assert client.post(URL, json=payload).json()["items"][0]["result"] == "missed"
    with connect() as db:
        db.execute("DELETE FROM words WHERE id=?", (payload["word_id"],))
    assert len(client.get(URL).json()["items"]) == 2
    tomorrow = study_day_start(datetime.now(UTC)) + timedelta(days=1)
    monkeypatch.setattr(beacon, "_now", lambda: tomorrow)
    assert client.post(URL, json=payload).status_code == 409
    assert client.get(URL).json()["day"] == tomorrow.date().isoformat()


@pytest.mark.parametrize(
    ("raw", "answer", "reading", "lang", "ok"),
    [
        ("Ｆｉｇｕｒｅ　ＯＵＴ", "figure out", "", "en", True),
        ("wont", "won’t", "", "en", False),
        ("I'M", "I’m", "", "en", True),
        ("ﾃﾞﾝｼｬ", "電車", "でんしゃ", "ja", True),
        ("でんしゃ", "電車", "でんしゃ", "ja", True),
        ("電車", "電車", "でんしゃ", "ja", True),
        ("でんしや", "電車", "でんしゃ", "ja", False),
        ("  ", "電車", "", "ja", False),
    ],
)
def test_spelling(raw, answer, reading, lang, ok):
    from app.routers.beacon import matches

    assert matches(raw, answer, reading, lang) is ok


def test_only_earlier_days_participate_even_when_less_than_five_are_available(client):
    words = seed(client, (0, 0, 0, 0, 3))
    board = client.get(URL).json()
    assert [item["id"] for item in board["items"]] == [list(words)[-1]]
    assert not board["warmup"]
    assert client.post(URL, json=move(client, board, "answer", " ")).status_code == 422
    assert client.post(URL, json=move(client, board, "answer", "x", word_id=list(words)[0])).status_code == 409
    with connect() as db:
        assert db.execute("SELECT count(*) FROM user_beacon").fetchone()[0] == 0


def test_japanese_reading_can_light_the_beacon_and_retries_stay_out_of_fsrs(client):
    words = seed(client, (1,), lang="ja")
    board = client.get(URL).json()
    word = next(iter(words.values()))
    assert word["reading"]
    answer = client.post(URL, json=move(client, board, "answer", word["reading"])).json()
    assert answer["items"][0]["result"] == "known"
    with connect() as db:
        assert db.execute("SELECT reps FROM user_review_states").fetchone()[0] == 1
