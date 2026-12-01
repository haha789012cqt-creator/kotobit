from datetime import UTC, datetime, timedelta

import pytest

from app.auth import study_day_start
from app.db import connect, utc_timestamp
from test_auth_rbac import patch_user, register


@pytest.fixture
def learner(client):
    session, user = register(client.app, "18217778517")
    patch_user(client, user, permissions_override=["vocab.read", "review.use"])
    return session, user


def add_word(text, *, lang="en", reading="", owner_id=None, deck_id=None):
    now = utc_timestamp()
    with connect() as conn:
        word_id = conn.execute(
            """INSERT INTO words(lang, text, reading, meaning_zh, owner_user_id, created_at, updated_at)
               VALUES (?, ?, ?, '词义', ?, ?, ?) RETURNING id""",
            (lang, text, reading, owner_id, now, now),
        ).fetchone()[0]
        if deck_id:
            conn.execute("INSERT INTO deck_words(deck_id, word_id) VALUES (?, ?)", (deck_id, word_id))
        return word_id


def add_deck(deck_id, owner_id=None):
    now = utc_timestamp()
    with connect() as conn:
        conn.execute("""INSERT INTO decks(id, name, lang, category, owner_user_id, created_at, updated_at)
                        VALUES (?, ?, 'mixed', 'custom', ?, ?, ?)""",
                     (deck_id, deck_id, owner_id, now, now))


def set_state(user_id, word_id, *, state=2, stability=1, difficulty=3, lapses=0, reps=4, due=None, last=None):
    with connect() as conn:
        conn.execute(
            """INSERT INTO user_review_states(user_id, word_id, state, stability, difficulty, reps, lapses, due_at, last_review_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, word_id, state, stability, difficulty, reps, lapses, utc_timestamp(due), utc_timestamp(last)),
        )


def test_dictionary_lookup_order_and_candidates(learner, client, monkeypatch):
    from app import nlp

    session, _ = learner
    admin_id = client.get("/api/auth/me").json()["id"]
    eating = add_word("食べる", lang="ja", reading="たべる")
    sleeping = add_word("寝る", lang="ja", reading="ねる")
    english = add_word("Zephyrroot")
    candidate = add_word("Zephyrrooted")
    add_word("Zephyrrootx", owner_id=admin_id)
    add_word("Zephyrrootja", lang="ja")
    for number in range(6):
        add_word(f"Zephyrroot-extension-{number}")
    monkeypatch.setattr(nlp, "analyze_text", lambda text, lang: [
        {"is_word": False, "lemma": ""}, {"is_word": True, "lemma": "食べる"},
    ])

    def lookup(lang, query, **filters):
        response = session.get("/api/words/lookup", params={"lang": lang, "q": query, **filters})
        assert response.status_code == 200, response.text
        return response.json()

    assert lookup("en", "ZEPHYRROOT")["word"]["id"] == english
    assert lookup("ja", "たべる", lemma="寝る")["word"]["id"] == eating
    assert lookup("ja", "食べた", lemma="寝る")["word"]["id"] == sleeping
    assert lookup("ja", "食べた", lemma="無効")["word"]["id"] == eating
    fallback = lookup("en", 'phyrroot')
    assert (fallback["found"], fallback["word"], fallback["in_saved_deck"]) == (False, None, False)
    assert len(fallback["candidates"]) == 5
    assert candidate in [word["id"] for word in fallback["candidates"]]
    assert all(word["lang"] == "en" and set(word) == {"id", "lang", "text", "reading", "pitch_or_pos", "meaning_zh"}
               for word in fallback["candidates"])
    assert lookup("en", "Ze")["candidates"][0]["id"] == english
    assert lookup("en", '"-"')["candidates"] == []
    assert session.get("/api/words/lookup", params={"lang": "en", "q": "x" * 121}).status_code == 422


def test_mastery_batch_maps_every_matching_spelling(learner, client):
    session, user = learner
    admin_id = client.get("/api/auth/me").json()["id"]
    mastered = add_word("BatchMastered")
    learning = add_word("BatchLearning")
    new = add_word("BatchNew")
    add_word("BatchPrivate", owner_id=admin_id)
    set_state(user["id"], mastered, stability=21)
    set_state(user["id"], learning, stability=20.99)
    set_state(admin_id, new, stability=30)
    response = session.post("/api/words/mastery-batch", json={"lang": "en", "terms": [
        "BATCHMASTERED", "BatchMastered", "batchmastered", "batchmastered", "batchlearning", "batchnew", "batchprivate",
    ]})
    assert response.status_code == 200, response.text
    assert response.json() == {
        "word_ids": {"BATCHMASTERED": mastered, "BatchMastered": mastered, "batchmastered": mastered,
                     "batchlearning": learning, "batchnew": new},
        "statuses": {"BATCHMASTERED": "mastered", "BatchMastered": "mastered", "batchmastered": "mastered",
                     "batchlearning": "learning", "batchnew": "new"},
    }
    japanese = add_word("言葉A", lang="ja")
    response = session.post("/api/words/mastery-batch", json={"lang": "ja", "terms": ["言葉a", "言葉A"]})
    assert response.json() == {"word_ids": {"言葉A": japanese}, "statuses": {"言葉A": "new"}}
    accented = add_word("BatchCAFÉ")
    response = session.post("/api/words/mastery-batch", json={"lang": "en", "terms": ["batchcafé"]})
    assert response.json() == {"word_ids": {"batchcafé": accented}, "statuses": {"batchcafé": "new"}}
    terms = [f"unmatched-{index}" for index in range(399)] + ["batchnew"]
    assert session.post("/api/words/mastery-batch", json={"lang": "en", "terms": terms}).json()["word_ids"] == {"batchnew": new}
    assert session.post("/api/words/mastery-batch", json={"lang": "en", "terms": terms + ["extra"]}).status_code == 422


def test_save_and_unsave_public_words_with_read_permission(learner, client):
    session, user = learner
    deck_id = user["personal_deck_id"]
    admin = client.get("/api/auth/me").json()
    add_deck("public-bookmarks")
    word_id = add_word("BookmarkTarget", deck_id="public-bookmarks")
    private_id = add_word("BookmarkSecret", owner_id=admin["id"])
    with connect() as conn:
        conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
    url = f"/api/words/{word_id}"
    assert session.post(f"/api/words/{private_id}/save").status_code == 404
    for _ in range(2):
        response = session.post(url + "/save")
        assert response.status_code == 200, response.text
        assert response.json() == {"word_id": word_id, "saved": True, "deck_id": deck_id}
    assert session.get("/api/words/lookup?lang=en&q=BookmarkTarget").json()["in_saved_deck"]
    assert not client.get("/api/words/lookup?lang=en&q=BookmarkTarget").json()["in_saved_deck"]
    assert session.get(url).json()["deck_ids"] == ["public-bookmarks", deck_id]
    assert client.get(url).json()["deck_ids"] == ["public-bookmarks"]
    assert session.get("/api/words", params={"deck_id": deck_id}).json()["total"] == 1
    for _ in range(2):
        assert session.delete(url + "/save").json() == {"word_id": word_id, "saved": False, "deck_id": deck_id}
    assert session.delete(f"/api/words/{private_id}/save").status_code == 404
    assert session.get(url).json()["deck_ids"] == ["public-bookmarks"]
    session.post(url + "/save").raise_for_status()
    assert client.delete(url).status_code == 204
    assert session.get("/api/words", params={"deck_id": deck_id}).json()["total"] == 0


def test_related_words_rank_kanji_and_english_families(learner, client):
    session, _ = learner
    admin_id = client.get("/api/auth/me").json()["id"]
    japanese = add_word("森森猫", lang="ja")
    best = add_word("猫の森林", lang="ja")
    next_best = add_word("森猫物語集", lang="ja")
    single = add_word("森", lang="ja")
    add_word("森猫", lang="ja", owner_id=admin_id)
    kana = add_word("ひらがな", lang="ja")
    response = session.get(f"/api/words/{japanese}/related?limit=3")
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()] == [best, next_best, single]
    assert session.get(f"/api/words/{kana}/related").json() == []

    english = add_word("Comfortable")
    short = add_word("comfort")
    longer = add_word("comforting")
    hidden = add_word("comforts", owner_id=admin_id)
    add_word("discomfort")
    add_word("comfort", lang="ja")
    assert [item["id"] for item in session.get(f"/api/words/{english}/related").json()] == [short, longer]
    assert session.get(f"/api/words/{hidden}/related").status_code == 404
    assert session.get(f"/api/words/{english}/related?limit=25").status_code == 422


def test_study_plan_defaults_patch_and_deleted_deck_fallback(learner, client):
    session, user = learner
    admin_id = client.get("/api/auth/me").json()["id"]
    endpoint = "/api/review/plan"
    today = study_day_start(datetime.now(UTC))
    yesterday = today - timedelta(days=1)
    add_deck("study-plan")
    add_deck("private-plan", admin_id)
    new = add_word("PlanNew", deck_id="study-plan")
    old = add_word("PlanOld", deck_id="study-plan")
    hidden = add_word("PlanHidden", owner_id=admin_id, deck_id="study-plan")
    outside = add_word("PlanOutside")
    set_state(user["id"], old, due=yesterday)
    set_state(user["id"], outside, due=yesterday)
    set_state(user["id"], hidden, due=yesterday)
    with connect() as conn:
        conn.executemany("INSERT INTO user_review_logs(user_id, word_id, rating, reviewed_at) VALUES (?, ?, 3, ?)", [
            (user["id"], old, utc_timestamp(yesterday)), (user["id"], old, utc_timestamp(today)),
            (user["id"], new, utc_timestamp(today)), (user["id"], new, utc_timestamp(today)),
            (admin_id, outside, utc_timestamp(today)),
        ])
    response = session.get(endpoint)
    assert response.status_code == 200, response.text
    assert response.json() == {"active_deck_id": "", "daily_new_goal": 20, "daily_review_goal": 40,
                               "today_reviewed": 3, "today_new_learned": 1, "due_count": 2, "active_deck": None}
    assert session.patch(endpoint, json={"active_deck_id": "private-plan", "daily_new_goal": 12}).status_code == 404
    assert session.patch(endpoint, json={"daily_review_goal": 4}).status_code == 422
    assert session.patch(endpoint, json={"daily_new_goal": 201}).status_code == 422
    response = session.patch(endpoint, json={"active_deck_id": "study-plan", "daily_new_goal": 1, "daily_review_goal": 5})
    assert response.status_code == 200, response.text
    plan = response.json()
    assert (plan["active_deck_id"], plan["daily_new_goal"], plan["daily_review_goal"], plan["due_count"]) == ("study-plan", 1, 5, 1)
    assert plan["active_deck"] == {"deck_id": "study-plan", "name": "study-plan", "lang": "mixed", "category": "custom",
                                   "total_words": 2, "mastered_count": 0, "learning_count": 1, "new_count": 1,
                                   "due_count": 1, "estimated_days_left": 1}
    assert session.get(endpoint).json() == plan
    assert session.patch(endpoint, json={"active_deck_id": ""}).json()["active_deck"] is None
    session.patch(endpoint, json={"active_deck_id": "study-plan"}).raise_for_status()
    with connect() as conn:
        conn.execute("DELETE FROM decks WHERE id = 'study-plan'")
    plan = session.get(endpoint).json()
    assert (plan["active_deck_id"], plan["active_deck"], plan["due_count"], plan["daily_new_goal"]) == ("", None, 2, 1)


def test_master_and_unmaster_skip_and_restore_queue_without_fake_logs(learner, client):
    session, user = learner
    admin_id = client.get("/api/auth/me").json()["id"]
    add_deck("zap-lab")
    word_id = add_word("ZapWord", deck_id="zap-lab")
    other_id = add_word("FirstZap", deck_id="zap-lab")
    hidden_id = add_word("ZapSecret", owner_id=admin_id, deck_id="zap-lab")
    set_state(user["id"], word_id, state=3, lapses=2, reps=7)
    set_state(admin_id, word_id, state=1, lapses=3)
    payload = {"word_id": word_id}
    endpoint = "/api/review"
    for action in ("master", "unmaster"):
        assert session.post(f"{endpoint}/{action}", json={"word_id": hidden_id}).status_code == 404
    response = session.post(f"{endpoint}/master", json=payload)
    assert response.status_code == 200, response.text
    state = response.json()
    assert [state[key] for key in ("state", "stability", "difficulty", "reps", "lapses")] == [2, 3650.0, 1.0, 7, 2]
    assert datetime.fromisoformat(state["due_at"]) - datetime.fromisoformat(state["last_review_at"]) == timedelta(days=3650)
    assert session.post(f"{endpoint}/master", json={"word_id": other_id}).json()["reps"] == 1
    assert session.get(f"{endpoint}/queue?deck_id=zap-lab").json() == []
    for _ in range(2):
        response = session.post(f"{endpoint}/unmaster", json=payload)
        assert response.status_code == 200, response.text
        assert [response.json()[key] for key in ("state", "reps", "lapses")] == [0, 0, 0]
    assert [word["id"] for word in session.get(f"{endpoint}/queue?deck_id=zap-lab").json()] == [word_id]
    assert client.get(f"/api/words/{word_id}").json()["review_state"]["lapses"] == 3
    assert session.get(f"{endpoint}/plan").json()["today_reviewed"] == 0


def test_mistakes_filter_order_and_pagination(learner, client):
    session, user = learner
    add_deck("mistake-lab")
    admin_id = client.get("/api/auth/me").json()["id"]
    add_deck("hidden-mistakes", admin_id)
    today = datetime.now(UTC)
    first = add_word("MistakeFirst", deck_id="mistake-lab")
    second = add_word("MistakeSecond", deck_id="mistake-lab")
    older = add_word("MistakeOlder", deck_id="mistake-lab")
    last = add_word("MistakeLast", deck_id="mistake-lab")
    ja = add_word("誤り", lang="ja", deck_id="mistake-lab")
    hidden = add_word("MistakeHidden", owner_id=admin_id, deck_id="mistake-lab")
    other_deck = add_word("MistakeOtherDeck", deck_id="hidden-mistakes")
    add_word("MistakeNeverReviewed", deck_id="mistake-lab")
    for word_id, state, lapses, difficulty, last_review in (
        (first, 2, 2, 2, today), (second, 2, 1, 7, today), (older, 2, 1, 7, today - timedelta(days=1)),
        (last, 3, 0, 1, today), (ja, 3, 0, 1, today), (hidden, 3, 9, 10, today), (other_deck, 2, 1, 5, today),
    ):
        set_state(user["id"], word_id, state=state, lapses=lapses, difficulty=difficulty, last=last_review)
    endpoint = "/api/review/mistakes"
    response = session.get(endpoint, params={"deck_id": "mistake-lab", "lang": "en", "limit": 2, "offset": 1})
    assert response.status_code == 200, response.text
    page = response.json()
    assert (page["total"], page["limit"], page["offset"]) == (4, 2, 1)
    assert [item["id"] for item in page["items"]] == [second, older]
    assert [item["id"] for item in session.get(endpoint, params={"lang": "ja"}).json()["items"]] == [ja]
    assert session.get(endpoint, params={"deck_id": "hidden-mistakes"}).json()["total"] == 0


def test_review_analytics_period_retention_streak_and_distinct_totals(learner, client):
    session, user = learner
    admin = client.get("/api/auth/me").json()
    today = study_day_start(datetime.now(UTC))
    add_deck("analytics-active")
    add_deck("analytics-empty")
    mastered = add_word("AnalyticsMastered", deck_id="analytics-active")
    learning = add_word("AnalyticsLearning", deck_id="analytics-active")
    new = add_word("AnalyticsNew", deck_id="analytics-active")
    hidden = add_word("AnalyticsHidden", owner_id=admin["id"], deck_id="analytics-active")
    set_state(user["id"], mastered, stability=21, due=today + timedelta(days=1))
    set_state(user["id"], learning, state=3, due=today)
    set_state(user["id"], hidden, stability=100)
    with connect() as conn:
        conn.execute("INSERT INTO deck_words(deck_id, word_id) VALUES (?, ?)", (user["personal_deck_id"], mastered))
        conn.executemany("INSERT INTO user_review_logs(user_id, word_id, rating, reviewed_at) VALUES (?, ?, ?, ?)", [
            (user["id"], mastered, 3, utc_timestamp(today)), (user["id"], learning, 1, utc_timestamp(today)),
            (user["id"], new, 2, utc_timestamp(today - timedelta(days=1))),
            (user["id"], new, 4, utc_timestamp(today - timedelta(days=6))),
            (user["id"], new, 1, utc_timestamp(today - timedelta(days=7))),
            (user["id"], new, 1, utc_timestamp(today + timedelta(days=1))), (admin["id"], new, 1, utc_timestamp(today)),
        ])
    endpoint = "/api/review/analytics"
    response = session.get(endpoint, params={"days": 7})
    assert response.status_code == 200, response.text
    analytics = response.json()
    assert analytics["heatmap"] == [{"date": (today - timedelta(days=ago)).date().isoformat(), "count": count}
                                    for ago, count in ((6, 1), (1, 1), (0, 2))]
    assert analytics["totals"] == {"total_mastered": 1, "total_learning": 1, "total_mistakes": 1,
                                   "total_reviews_period": 4, "streak": 2, "retention_rate": 75.0}
    deck, saved = analytics["deck_progress"][:2]
    assert (deck["deck_id"], saved["deck_id"]) == ("analytics-active", user["personal_deck_id"])
    assert admin["personal_deck_id"] not in [item["deck_id"] for item in analytics["deck_progress"]]
    assert [deck[key] for key in ("total_words", "mastered_count", "learning_count", "new_count", "due_count")] == [3, 1, 1, 1, 1]
    assert client.get(endpoint).json()["totals"]["retention_rate"] == 0.0
    assert session.get(endpoint, params={"days": 366}).status_code == 422


@pytest.mark.parametrize(("method", "path", "params", "payload"), [
    ("GET", "/words/lookup", {"lang": "en", "q": "word"}, None),
    ("POST", "/words/mastery-batch", None, {"lang": "en", "terms": []}),
    ("POST", "/words/1/save", None, None), ("DELETE", "/words/1/save", None, None),
    ("GET", "/words/1/related", None, None), ("GET", "/review/plan", None, None),
    ("PATCH", "/review/plan", None, {"daily_new_goal": 10}),
    ("POST", "/review/master", None, {"word_id": 1}), ("POST", "/review/unmaster", None, {"word_id": 1}),
    ("GET", "/review/mistakes", None, None), ("GET", "/review/analytics", None, None),
    ("POST", "/reading/import-text", None, {"lang": "en", "title": "Text", "text": "A long enough passage for this test."}),
    ("POST", "/reading/1/questions", None, {}),
])
def test_learning_endpoints_require_permissions(app_client, method, path, params, payload):
    assert app_client.request(method, "/api" + path, params=params, json=payload).status_code == 401
    session, _ = register(app_client.app, "18217778517")
    assert session.request(method, "/api" + path, params=params, json=payload).status_code == 403


def test_daily_plan_limits_new_and_due_independently(learner):
    session, user = learner
    add_deck("bounded-plan")
    new = [add_word(f"unseen-{i}", deck_id="bounded-plan") for i in range(3)]
    due = [add_word(f"due-{i}", deck_id="bounded-plan") for i in range(7)]
    yesterday = datetime.now(UTC) - timedelta(days=1)
    for word_id in due:
        set_state(user["id"], word_id, due=yesterday, last=yesterday)
        with connect() as conn:
            conn.execute("INSERT INTO user_review_logs(user_id, word_id, rating, reviewed_at) VALUES (?, ?, 3, ?)",
                         (user["id"], word_id, utc_timestamp(yesterday)))
    add_word("other-deck")
    session.patch("/api/review/plan", json={"active_deck_id": "bounded-plan", "daily_new_goal": 1,
                                           "daily_review_goal": 5}).raise_for_status()
    def queue(**params):
        res = session.get("/api/review/quiz", params={"daily_plan": "true", **params})
        res.raise_for_status()
        return [card["id"] for card in res.json()]
    assert queue() == due[:5] + new[:1]
    assert queue(limit=2) == due[:2]
    for word_id in due[:5]:
        session.post("/api/review/submit", json={"word_id": word_id, "rating": 3}).raise_for_status()
    assert queue() == new[:1]
    session.post("/api/review/submit", json={"word_id": new[0], "rating": 3}).raise_for_status()
    assert queue() == []
    assert session.get("/api/review/quiz", params={"deck_id": "bounded-plan"}).json()


def test_local_midnight_aligns_plan_heatmap_and_streak(learner, monkeypatch):
    from app.routers import review as review_router

    class AtShanghaiMidnight(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 1, 16, 0, 2, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(review_router, "datetime", AtShanghaiMidnight)
    session, learner_user = learner
    first = add_word("midnight-one")
    second = add_word("midnight-two")
    with connect() as db:
        db.executemany("INSERT INTO user_review_logs(user_id,word_id,rating,reviewed_at) VALUES (?,?,3,?)", [
            (learner_user["id"], first, "2026-12-01T15:59:59.999999+00:00"),
            (learner_user["id"], second, "2026-12-01T16:00:00.000000+00:00"),
        ])
    stats = session.get("/api/review/stats").json()
    assert (stats["today_reviewed"], stats["streak"]) == (1, 2)
    plan = session.get("/api/review/plan").json()
    assert (plan["today_new_learned"], plan["today_reviewed"]) == (1, 1)
    analytics = session.get("/api/review/analytics").json()
    assert analytics["through_date"] == "2026-12-02"
    assert analytics["heatmap"] == [{"date": "2026-12-01", "count": 1}, {"date": "2026-12-02", "count": 1}]
    assert analytics["totals"]["streak"] == 2
