import json
import sqlite3
from collections.abc import Collection
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from math import ceil
from string import ascii_lowercase, ascii_uppercase
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from ..auth import User, require_permission, study_day_start
from ..catalog import VISIBLE_DECK, VISIBLE_WORD, JsonObject, new_review_state, visible_word, word_details
from ..db import utc_timestamp
from ..fsrs import MASTERED_STABILITY_DAYS, NEW, RELEARNING, REVIEW, preview_intervals, schedule_review
from ..schemas import (
    MAX_SQLITE_INTEGER, DeckProgress, ForecastDay, Lang, QuizCard, ReviewAnalytics, ReviewCard, ReviewForecast,
    ReviewState, ReviewSubmit,
    ReviewWordRequest, StudyJournal, StudyPlanDetail, StudyPlanPatch, StudyPostcard, MistakePage,
)
from ..video_quiz import select_video_example, verified_video_cues
from . import Db, PageLimit, PageOffset

router = APIRouter(prefix="/review", tags=["review"])
Reviewer = Annotated[User, Depends(require_permission("review.use"))]
MASTERED_STATE = f"(r.state = {REVIEW} AND r.stability >= {MASTERED_STABILITY_DAYS})"
LEARNING_STATE = f"(r.state > {NEW} AND NOT {MASTERED_STATE})"
DUE_STATE = f"(r.state > {NEW} AND r.due_at <= ?)"
ZAP_DAYS = 3650
# A failed first attempt does not increment FSRS lapses. Count the actual ratings too.
MISTAKE_HISTORY = """LEFT JOIN (
    SELECT word_id, count(*) AS misses, max(reviewed_at) AS last_wrong_at
    FROM user_review_logs WHERE user_id = ? AND rating = 1 AND reviewed_at < ? GROUP BY word_id
) m ON m.word_id = r.word_id"""
MISTAKE_STATE = f"""(r.state > {NEW} AND NOT (r.state = {REVIEW} AND r.stability = {ZAP_DAYS})
                     AND (r.lapses >= 1 OR r.state = {RELEARNING} OR m.misses > 0))"""
DEFAULT_DAILY_NEW_GOAL = 20
DEFAULT_DAILY_REVIEW_GOAL = 40
# Stored timestamps are UTC. Remove fractions before SQLite can round a late review into the next day.
LOCAL_REVIEW_DATE = "date(substr(reviewed_at, 1, 19), '+8 hours')"


def _check_round_owner(user: User, expected_user_id: int | None) -> None:
    if expected_user_id is not None and user.id != expected_user_id:
        raise HTTPException(409, "Practice account changed")


def _queue_words(
    conn: sqlite3.Connection, user_id: int, now: datetime, deck_id: str | None, lang: Lang | None, limit: int,
    kind: Literal["due", "new"] | None = None, *, video_cues: dict[str, JsonObject] | None = None,
) -> list[sqlite3.Row]:
    sql = "SELECT w.* FROM words w LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?"
    if deck_id is not None:
        sql += " JOIN deck_words dw ON dw.word_id = w.id JOIN decks d ON d.id = dw.deck_id"
    sql += f" WHERE (coalesce(r.state, 0) = 0 OR r.due_at <= ?) AND {VISIBLE_WORD}"
    params = [user_id, utc_timestamp(now), user_id]
    if deck_id is not None:
        sql += f" AND dw.deck_id = ? AND {VISIBLE_DECK}"
        params.extend((deck_id, user_id))
    if kind == "new":
        sql += " AND coalesce(r.state, 0) = 0"
    elif kind == "due":
        sql += " AND r.state > 0"
    if lang:
        sql += " AND w.lang = ?"
        params.append(lang)
    if video_cues is not None:
        sql += """ AND EXISTS (
            SELECT 1 FROM examples e LEFT JOIN media_assets m ON m.id = e.media_id
            WHERE e.word_id = w.id AND trim(e.sentence) <> '' AND trim(e.translation_zh) <> '' AND (
                (e.source_type = 'anime' AND instr(m.video_path, ?) = 1 AND instr(m.video_path, '/../') = 0
                 AND lower(substr(m.video_path,-4)) = '.mp4')
                OR w.text IN (SELECT value FROM json_each(?))
            ))"""
        params.extend((f"clips/{deck_id}/", json.dumps(list(video_cues), ensure_ascii=False)))
    position = "dw.sort_order, " if deck_id is not None else ""
    return conn.execute(
        f"{sql} ORDER BY coalesce(r.state, 0) = 0, CASE WHEN r.state <> 0 THEN r.due_at END, {position}w.id LIMIT ?",
        (*params, limit),
    ).fetchall()


def _review_cards(conn: sqlite3.Connection, rows: list[sqlite3.Row], user_id: int, now: datetime) -> list[JsonObject]:
    cards = word_details(conn, rows, user_id)
    for card in cards:
        card["interval_previews"] = preview_intervals(card["review_state"], now)
    return cards


@router.get("/queue", response_model=list[ReviewCard])
def review_queue(
    conn: Db, user: Reviewer, deck_id: str | None = None, lang: Lang | None = None, limit: PageLimit = 20,
) -> list[JsonObject]:
    now = datetime.now(UTC)
    conn.execute("BEGIN")
    return _review_cards(conn, _queue_words(conn, user.id, now, deck_id, lang, limit), user.id, now)


def _custom_words(conn: sqlite3.Connection, user_id: int, word_ids: str, deck_id: str | None = None) -> list[sqlite3.Row]:
    parts = word_ids.split(",", 30)
    if len(parts) > 30:
        raise HTTPException(422, "word_ids must contain 1 to 30 positive integer IDs")
    ids = []
    for part in parts:
        token = part.strip().lstrip("0")
        if not (token.isascii() and token.isdecimal() and len(token) <= 19) or int(token) > MAX_SQLITE_INTEGER:
            raise HTTPException(422, "word_ids must contain 1 to 30 positive integer IDs")
        ids.append(int(token))
    placeholders = ",".join("?" for _ in ids)
    sql = f"SELECT w.* FROM words w WHERE w.id IN ({placeholders}) AND {VISIBLE_WORD}"
    args: list[int | str] = [*ids, user_id]
    if deck_id is not None:
        sql += f""" AND EXISTS (SELECT 1 FROM deck_words dw JOIN decks d ON d.id = dw.deck_id
                               WHERE dw.word_id = w.id AND d.id = ? AND {VISIBLE_DECK})"""
        args.extend([deck_id, user_id])
    rows = {row["id"]: row for row in conn.execute(sql, args)}
    return [rows[word_id] for word_id in ids if word_id in rows]


SQLITE_LOWER = str.maketrans(ascii_uppercase, ascii_lowercase)


def _distractor_pool(
    conn: sqlite3.Connection, languages: Collection[str], user_id: int, deck_id: str | None,
) -> sqlite3.Cursor:
    """Stream candidates from a random ID pivot, wrapping once without a catalog-wide sort."""
    langs = tuple(languages)
    lang_placeholders = ",".join("?" for _ in langs)
    columns = "w.id AS word_id, w.text, coalesce(w.reading, '') AS reading, w.meaning_zh, w.lang"
    filters = f"w.lang IN ({lang_placeholders}) AND {VISIBLE_WORD}"
    if deck_id is not None:
        tables = "decks d CROSS JOIN deck_words dw CROSS JOIN words w"
        filters += f" AND d.id = ? AND {VISIBLE_DECK} AND dw.deck_id = d.id AND w.id = dw.word_id"
        id_column = "dw.word_id"
        params = (*langs, user_id, deck_id, user_id)
    else:
        tables, id_column = "words w NOT INDEXED", "w.id"
        params = (*langs, user_id)
    select = f"SELECT {columns} FROM pivot CROSS JOIN {tables} WHERE {filters} AND {id_column}"
    return conn.execute(
        f"""WITH pivot AS MATERIALIZED (
                SELECT 1 + (random() & 9223372036854775807) % max(coalesce(max(id), 1), 1) AS word_id FROM words
            )
            {select} >= pivot.word_id
            UNION ALL
            {select} < pivot.word_id""",
        (*params, *params),
    )


def _batch_distractors(
    conn: sqlite3.Connection, cards: list[JsonObject], user_id: int, deck_id: str | None,
) -> dict[int, list[JsonObject]]:
    answers: dict[int, list[JsonObject]] = {card["id"]: [] for card in cards}
    pending: dict[str, dict[int, tuple[str, str]]] = {}
    for card in cards:
        pending.setdefault(card["lang"], {})[card["id"]] = (card["text"].translate(SQLITE_LOWER), card["meaning_zh"])

    for scope in (None,) if deck_id is None else (deck_id, None):
        if not pending:
            break
        with closing(_distractor_pool(conn, pending, user_id, scope)) as pool:
            for row in pool:
                lang = row["lang"]
                if lang not in pending:
                    continue
                waiting = pending[lang]
                candidate = dict(row)
                candidate.pop("lang")
                word_id, text, meaning = row["word_id"], row["text"].translate(SQLITE_LOWER), row["meaning_zh"]
                for card_id, (headword, definition) in list(waiting.items()):
                    choices = answers[card_id]
                    if (card_id == word_id or headword == text or definition == meaning
                            or any(choice["word_id"] == word_id for choice in choices)):
                        continue
                    choices.append(candidate)
                    if len(choices) == 3:
                        del waiting[card_id]
                if not waiting:
                    del pending[lang]
                    if not pending:
                        break
    return answers


def _daily_plan_words(
    conn: sqlite3.Connection, user_id: int, now: datetime, limit: int, plan: StudyPlanDetail | None = None,
) -> list[sqlite3.Row]:
    plan = plan or _study_plan(conn, user_id, now)
    deck_id = plan.active_deck_id or None
    previous_reviews = plan.today_reviewed - plan.today_new_learned
    due_limit = min(limit, plan.due_count, max(0, plan.daily_review_goal - previous_reviews))
    rows = _queue_words(conn, user_id, now, deck_id, None, due_limit, "due") if due_limit else []
    new_limit = min(limit - len(rows), max(0, plan.daily_new_goal - plan.today_new_learned))
    if new_limit:
        rows.extend(_queue_words(conn, user_id, now, deck_id, None, new_limit, "new"))
    return rows


@router.get("/quiz", response_model=list[QuizCard], response_model_exclude_unset=True)
def review_quiz(
    conn: Db, user: Reviewer, deck_id: str | None = None, lang: Lang | None = None, limit: PageLimit = 15,
    word_ids: str | None = None, daily_plan: bool = False, video_only: bool = False, resume: bool = False,
    expected_user_id: int | None = None, due_only: bool = False,
) -> list[JsonObject]:
    _check_round_owner(user, expected_user_id)
    now = datetime.now(UTC)
    conn.execute("BEGIN")
    cues = None
    if due_only and (word_ids is not None or daily_plan or video_only or resume):
        raise HTTPException(422, "到期复习不能和其他出题范围一起使用。")
    if resume and (not word_ids or daily_plan):
        raise HTTPException(422, "A resumed quiz requires saved word IDs")
    if video_only:
        if not deck_id or daily_plan or (word_ids is not None and not resume):
            raise HTTPException(422, "A video quiz requires one selected anime deck")
        deck = conn.execute("SELECT meta_json FROM decks WHERE id = ? AND owner_user_id IS NULL AND category = 'anime'",
                            (deck_id,)).fetchone()
        if deck is None:
            raise HTTPException(404, "Anime deck not found")
        cues = verified_video_cues(json.loads(deck["meta_json"]), deck_id)
    if resume and word_ids:
        rows = _custom_words(conn, user.id, word_ids, deck_id)
    elif video_only:
        rows = _queue_words(conn, user.id, now, deck_id, lang, limit, video_cues=cues)
    elif due_only:
        rows = _queue_words(conn, user.id, now, deck_id, lang, limit, "due")
    elif daily_plan:
        if word_ids is not None or lang is not None or deck_id is not None:
            raise HTTPException(422, "A daily plan uses the learner's saved deck and goals")
        rows = _daily_plan_words(conn, user.id, now, limit)
    elif word_ids is not None:
        rows = _custom_words(conn, user.id, word_ids)
    else:
        rows = _queue_words(conn, user.id, now, deck_id, lang, limit)
    cards = _review_cards(conn, rows, user.id, now)
    if cues is not None and deck_id is not None:
        cards = [card for card in cards if select_video_example(card, deck_id, cues)]
    distractors = _batch_distractors(conn, cards, user.id, deck_id)
    for card in cards:
        card["distractors"] = distractors[card["id"]]
    return cards


@router.post("/submit")
def submit_review(payload: ReviewSubmit, conn: Db, user: Reviewer) -> JsonObject:
    _check_round_owner(user, payload.expected_user_id)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        word = visible_word(conn, payload.word_id, user.id)
        if word is None:
            raise HTTPException(404, "Word not found")
        if payload.request_id is not None:
            receipt = conn.execute(
                """SELECT l.word_id, l.rating, r.result_json FROM user_review_receipts r
                   JOIN user_review_logs l ON l.id = r.log_id WHERE r.user_id = ? AND r.request_id = ?""",
                (user.id, payload.request_id),
            ).fetchone()
            if receipt:
                if (receipt["word_id"], receipt["rating"]) != (payload.word_id, payload.rating):
                    raise HTTPException(409, "Review request ID already used for a different answer")
                return json.loads(receipt["result_json"])
        row = conn.execute("SELECT * FROM user_review_states WHERE user_id = ? AND word_id = ?",
                           (user.id, payload.word_id)).fetchone()
        now = datetime.now(UTC)
        result = schedule_review(dict(row) if row else new_review_state(word["created_at"]), payload.rating, now)
        conn.execute(
            """INSERT INTO user_review_states (user_id, word_id, state, stability, difficulty, reps,
                                                 lapses, last_review_at, due_at)
               VALUES (:user_id, :word_id, :state, :stability, :difficulty, :reps, :lapses, :last_review_at, :due_at)
               ON CONFLICT (user_id, word_id) DO UPDATE SET state = excluded.state, stability = excluded.stability,
               difficulty = excluded.difficulty, reps = excluded.reps, lapses = excluded.lapses,
               last_review_at = excluded.last_review_at, due_at = excluded.due_at""",
            dict(result, word_id=payload.word_id, user_id=user.id),
        )
        log = conn.execute("INSERT INTO user_review_logs (user_id, word_id, rating, reviewed_at) VALUES (?, ?, ?, ?)",
                           (user.id, payload.word_id, payload.rating, result["last_review_at"]))
        response = dict(result, word_id=payload.word_id, interval_previews=preview_intervals(result, now))
        if payload.request_id is not None:
            conn.execute("INSERT INTO user_review_receipts(user_id, request_id, log_id, result_json) VALUES (?, ?, ?, ?)",
                         (user.id, payload.request_id, log.lastrowid, json.dumps(response, separators=(",", ":"))))
    return response


@router.get("/stats")
def review_stats(conn: Db, user: Reviewer) -> dict[str, int]:
    now = datetime.now(UTC)
    today_start = study_day_start(now)
    conn.execute("BEGIN")
    logs = (f"FROM user_review_logs l JOIN words w ON w.id = l.word_id WHERE l.user_id = ? AND {VISIBLE_WORD}")
    states = (f"FROM user_review_states r JOIN words w ON w.id = r.word_id WHERE r.user_id = ? AND {VISIBLE_WORD}")
    tomorrow = utc_timestamp(today_start + timedelta(days=1))
    today_reviewed = conn.execute(f"SELECT count(*) {logs} AND reviewed_at >= ? AND reviewed_at < ?",
                                  (user.id, user.id, utc_timestamp(today_start), tomorrow)).fetchone()[0]
    due = conn.execute(f"SELECT count(*) {states} AND state <> ? AND due_at <= ?",
                       (user.id, user.id, NEW, utc_timestamp(now))).fetchone()[0]
    mastered = conn.execute(f"SELECT count(*) {states} AND state = ? AND stability >= ?",
                            (user.id, user.id, REVIEW, MASTERED_STABILITY_DAYS)).fetchone()[0]
    streak = 0
    current_day = today_start.date() - timedelta(days=int(not today_reviewed))
    for row in conn.execute(
        f"SELECT DISTINCT {LOCAL_REVIEW_DATE} AS day {logs} AND reviewed_at < ? ORDER BY day DESC",
        (user.id, user.id, tomorrow),
    ):
        if row["day"] != current_day.isoformat():
            break
        streak += 1
        current_day -= timedelta(days=1)
    return {"today_reviewed": today_reviewed, "due_count": due, "mastered_count": mastered, "streak": streak}


def _deck_progress(
    conn: sqlite3.Connection, user_id: int, now: datetime, new_goal: int, deck_id: str | None = None,
) -> list[DeckProgress]:
    deck_filter = "AND d.id = ?" if deck_id is not None else ""
    params = (utc_timestamp(now), user_id, user_id, user_id)
    rows = conn.execute(
        f"""SELECT d.id AS deck_id, d.name, d.lang, d.category, count(w.id) AS total_words,
                   count(*) FILTER (WHERE {MASTERED_STATE}) AS mastered_count,
                   count(*) FILTER (WHERE {LEARNING_STATE}) AS learning_count,
                   count(*) FILTER (WHERE {DUE_STATE}) AS due_count
            FROM decks d LEFT JOIN deck_words dw ON dw.deck_id = d.id
            LEFT JOIN words w ON w.id = dw.word_id AND {VISIBLE_WORD}
            LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?
            WHERE {VISIBLE_DECK} {deck_filter} GROUP BY d.id
            ORDER BY (learning_count + mastered_count) DESC, total_words DESC, d.id""",
        (*params, deck_id) if deck_id is not None else params,
    )
    progress = []
    for row in rows:
        new_count = row["total_words"] - row["mastered_count"] - row["learning_count"]
        progress.append(DeckProgress(**dict(row), new_count=new_count,
                                     estimated_days_left=(new_count + new_goal - 1) // new_goal))
    return progress


def _study_preferences(conn: sqlite3.Connection, user_id: int) -> tuple[str, int, int]:
    row = conn.execute(
        "SELECT active_deck_id, daily_new_goal, daily_review_goal FROM user_study_plans WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return "", DEFAULT_DAILY_NEW_GOAL, DEFAULT_DAILY_REVIEW_GOAL
    return row["active_deck_id"], row["daily_new_goal"], row["daily_review_goal"]


def _study_plan(conn: sqlite3.Connection, user_id: int, now: datetime) -> StudyPlanDetail:
    active_id, new_goal, review_goal = _study_preferences(conn, user_id)
    decks = _deck_progress(conn, user_id, now, new_goal, active_id) if active_id else []
    active = decks[0] if decks else None
    due_count = active.due_count if active else conn.execute(
        f"""SELECT count(*) FROM user_review_states r JOIN words w ON w.id = r.word_id
            WHERE r.user_id = ? AND {VISIBLE_WORD} AND {DUE_STATE}""", (user_id, user_id, utc_timestamp(now)),
    ).fetchone()[0]
    today = study_day_start(now)
    start, end = utc_timestamp(today), utc_timestamp(today + timedelta(days=1))
    reviewed, new_learned = conn.execute(
        """WITH today_words AS (
               SELECT word_id, count(*) AS reviews FROM user_review_logs
               WHERE user_id = ? AND reviewed_at >= ? AND reviewed_at < ? GROUP BY word_id
           )
           SELECT coalesce(sum(reviews), 0), count(*) FILTER (WHERE NOT EXISTS (
               SELECT 1 FROM user_review_logs previous
               WHERE previous.user_id = ? AND previous.word_id = today_words.word_id AND previous.reviewed_at < ?
           )) FROM today_words""", (user_id, start, end, user_id, start),
    ).fetchone()
    return StudyPlanDetail(active_deck_id=active.deck_id if active else "", daily_new_goal=new_goal,
                           daily_review_goal=review_goal, today_reviewed=reviewed, today_new_learned=new_learned,
                           due_count=due_count, active_deck=active)


@router.get("/plan")
def get_study_plan(conn: Db, user: Reviewer) -> StudyPlanDetail:
    conn.execute("BEGIN")
    return _study_plan(conn, user.id, datetime.now(UTC))


def _arcade_recovery(conn: Db, user: User, now: datetime) -> list[int]:
    if "vocab.read" not in user.permissions:
        return []
    # Respect the FSRS due date, even when an old game mistake is still in the arcade notebook.
    rows = conn.execute(
        """SELECT DISTINCT w.id FROM user_arcade a, json_each(a.data, '$.missed') m
           JOIN words w ON w.id = m.value AND w.owner_user_id IS NULL
           LEFT JOIN user_review_states r ON r.user_id = a.user_id AND r.word_id = w.id
           WHERE a.user_id = ? AND (coalesce(r.state, 0) = 0 OR r.due_at <= ?)
           ORDER BY m.key LIMIT 5""", (user.id, utc_timestamp(now)),
    )
    return [row[0] for row in rows]


def _forecast(conn: Db, user_id: int, now: datetime, deck: str = "") -> ReviewForecast:
    """Seven Shanghai calendar days. Include overdue cards in the first column only."""
    midnight = study_day_start(now)
    today = midnight.date()
    days = {today + timedelta(days=i): ForecastDay(day=today + timedelta(days=i)) for i in range(7)}
    now_text = utc_timestamp(now)
    params = [now_text, today.isoformat(), now_text, now_text, user_id, user_id,
              utc_timestamp(midnight + timedelta(days=7))]
    scope = ""
    if deck:
        scope = f"""AND EXISTS (SELECT 1 FROM decks d JOIN deck_words dw ON dw.deck_id = d.id
                                WHERE d.id = ? AND dw.word_id = w.id AND {VISIBLE_DECK})"""
        params.extend([deck, user_id])
    rows = conn.execute(
        f"""SELECT CASE WHEN r.due_at <= ? THEN ? ELSE date(substr(r.due_at,1,19), '+8 hours') END AS day,
                   count(*) FILTER (WHERE r.due_at <= ?) AS due_now,
                   min(r.due_at) FILTER (WHERE r.due_at > ?) AS next_due,
                   count(*) FILTER (WHERE w.lang='ja') AS ja, count(*) FILTER (WHERE w.lang='en') AS en
            FROM user_review_states r JOIN words w ON w.id=r.word_id
            WHERE r.user_id=? AND {VISIBLE_WORD} AND r.state>0 AND r.due_at < ? {scope}
            GROUP BY day ORDER BY day""", params,
    )
    due_now, upcoming = 0, None
    for row in rows:
        day = days[date.fromisoformat(row["day"])]
        day.en, day.ja = row["en"], row["ja"]
        due_now += row["due_now"]
        if upcoming is None and row["next_due"]:
            upcoming = datetime.fromisoformat(row["next_due"])
    return ReviewForecast(due_now=due_now, next_due_at=upcoming, days=list(days.values()))


@router.get("/journal")
def study_journal(
    conn: Db, user: Reviewer, expected_user_id: int | None = None, before: date | None = None,
) -> StudyJournal:
    """Project the same confirmed reviews into both the home screen and the postcard album."""
    _check_round_owner(user, expected_user_id)
    now = datetime.now(UTC)
    midnight = study_day_start(now)
    today, tomorrow = midnight.date(), midnight + timedelta(days=1)
    conn.execute("BEGIN")
    plan = _study_plan(conn, user.id, now)
    logs = f"FROM user_review_logs l JOIN words w ON w.id = l.word_id WHERE l.user_id = ? AND {VISIBLE_WORD}"
    days = {
        date.fromisoformat(row["day"]): row["n"]
        for row in conn.execute(
            f"""SELECT {LOCAL_REVIEW_DATE} AS day, count(DISTINCT l.word_id) AS n {logs}
                AND reviewed_at < ? GROUP BY day ORDER BY day DESC""",
            (user.id, user.id, utc_timestamp(tomorrow)),
        )
    }
    streak = 0
    latest = today if today in days else today - timedelta(days=1)
    while latest - timedelta(days=streak) in days:
        streak += 1
    collected = [day for day, count in days.items() if count >= 5]
    cards = []
    for day in collected:
        if before and day >= before:
            continue
        # Only load IDs for this page. Later ratings cannot displace the day's first five words.
        start = midnight - (today - day)
        rows = conn.execute(
            f"""SELECT l.word_id {logs} AND reviewed_at >= ? AND reviewed_at < ?
                GROUP BY l.word_id ORDER BY min(reviewed_at), min(l.id) LIMIT 5""",
            (user.id, user.id, utc_timestamp(start), utc_timestamp(start + timedelta(days=1))),
        )
        cards.append(StudyPostcard(day=day, ids=[row[0] for row in rows], count=days[day]))
        if len(cards) == 12:
            break
    forecast = _forecast(conn, user.id, now)
    book = _forecast(conn, user.id, now, plan.active_deck_id) if plan.active_deck_id else None
    refresh_at = min(tomorrow, forecast.next_due_at or tomorrow)
    return StudyJournal(
        study_date=today, expires_in=max(1, ceil((refresh_at - now).total_seconds())),
        forecast=forecast, book_forecast=book,
        plan=plan, next_count=len(_daily_plan_words(conn, user.id, now, 5, plan)),
        week=[days.get(today - timedelta(days=i), 0) for i in range(6, -1, -1)],
        streak=streak, cards=cards, card_count=len(collected), recovery_ids=_arcade_recovery(conn, user, now),
    )


@router.patch("/plan")
def patch_study_plan(payload: StudyPlanPatch, conn: Db, user: Reviewer) -> StudyPlanDetail:
    _check_round_owner(user, payload.expected_user_id)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        active_id, new_goal, review_goal = _study_preferences(conn, user.id)
        if payload.active_deck_id is not None:
            active_id = payload.active_deck_id
            if active_id and conn.execute(f"SELECT 1 FROM decks d WHERE d.id = ? AND {VISIBLE_DECK}",
                                          (active_id, user.id)).fetchone() is None:
                raise HTTPException(404, "Deck not found")
        now = datetime.now(UTC)
        conn.execute(
            """INSERT INTO user_study_plans(user_id, active_deck_id, daily_new_goal, daily_review_goal, updated_at)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET active_deck_id = excluded.active_deck_id,
               daily_new_goal = excluded.daily_new_goal, daily_review_goal = excluded.daily_review_goal,
               updated_at = excluded.updated_at""",
            (user.id, active_id, payload.daily_new_goal or new_goal, payload.daily_review_goal or review_goal,
             utc_timestamp(now)),
        )
        return _study_plan(conn, user.id, now)


@router.post("/master")
def master_word(payload: ReviewWordRequest, conn: Db, user: Reviewer) -> ReviewState:
    _check_round_owner(user, payload.expected_user_id)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if visible_word(conn, payload.word_id, user.id) is None:
            raise HTTPException(404, "Word not found")
        now = datetime.now(UTC)
        row = conn.execute(
            """INSERT INTO user_review_states(user_id, word_id, state, stability, difficulty, reps, lapses,
                                               last_review_at, due_at)
               VALUES (?, ?, ?, ?, 1.0, 1, 0, ?, ?) ON CONFLICT(user_id, word_id) DO UPDATE SET
                   state = excluded.state, stability = excluded.stability, difficulty = excluded.difficulty,
                   reps = max(user_review_states.reps, excluded.reps), last_review_at = excluded.last_review_at,
                   due_at = excluded.due_at RETURNING *""",
            (user.id, payload.word_id, REVIEW, float(ZAP_DAYS), utc_timestamp(now), utc_timestamp(now + timedelta(days=ZAP_DAYS))),
        ).fetchone()
        return ReviewState.model_validate(dict(row))


@router.post("/unmaster")
def unmaster_word(payload: ReviewWordRequest, conn: Db, user: Reviewer) -> ReviewState:
    _check_round_owner(user, payload.expected_user_id)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        word = visible_word(conn, payload.word_id, user.id)
        if word is None:
            raise HTTPException(404, "Word not found")
        conn.execute("DELETE FROM user_review_states WHERE user_id = ? AND word_id = ?", (user.id, payload.word_id))
        return ReviewState.model_validate(new_review_state(word["created_at"]))


@router.get("/mistakes", response_model=MistakePage)
def review_mistakes(
    conn: Db, user: Reviewer, lang: Lang | None = None, deck_id: str | None = None,
    limit: PageLimit = 40, offset: PageOffset = 0, scope: Literal["all", "recent", "due"] = "all",
    q: Annotated[str, Query(max_length=200)] = "", expected_user_id: int | None = None,
) -> JsonObject:
    _check_round_owner(user, expected_user_id)
    now = datetime.now(UTC)
    midnight = study_day_start(now)
    conn.execute("BEGIN")
    filters = f"""FROM user_review_states r JOIN words w ON w.id = r.word_id {MISTAKE_HISTORY}
                  WHERE r.user_id = ? AND {VISIBLE_WORD} AND {MISTAKE_STATE}"""
    params: list[int | str] = [user.id, utc_timestamp(midnight + timedelta(days=1)), user.id, user.id]
    if deck_id is not None:
        filters += f""" AND EXISTS (SELECT 1 FROM deck_words dw JOIN decks d ON d.id = dw.deck_id
                                    WHERE dw.word_id = w.id AND dw.deck_id = ? AND {VISIBLE_DECK})"""
        params.extend((deck_id, user.id))
    if lang is not None:
        filters += " AND w.lang = ?"
        params.append(lang)
    if q.strip():
        filters += " AND (instr(lower(w.text), ?) OR instr(lower(w.reading), ?) OR instr(lower(w.meaning_zh), ?))"
        params.extend([q.strip().translate(SQLITE_LOWER)] * 3)
    if scope == "recent":
        filters += " AND m.last_wrong_at >= ?"
        params.append(utc_timestamp(midnight - timedelta(days=6)))
    elif scope == "due":
        filters += " AND r.due_at <= ?"
        params.append(utc_timestamp(now))
    order = {"all": "wrong_count DESC", "recent": "last_wrong_at DESC", "due": "r.due_at"}[scope]
    total = conn.execute(f"SELECT count(*) {filters}", params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT w.*, max(r.lapses, coalesce(m.misses, 1)) AS wrong_count, m.last_wrong_at
            {filters} ORDER BY {order}, r.difficulty DESC, r.last_review_at DESC, w.id LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    ).fetchall()
    return dict(items=word_details(conn, rows, user.id), total=total, limit=limit, offset=offset)


def _analytics_streak(conn: sqlite3.Connection, user_id: int, now: datetime, end: str) -> int:
    streak, day = 0, study_day_start(now).date()
    for row in conn.execute(
        f"""SELECT DISTINCT {LOCAL_REVIEW_DATE} AS day FROM user_review_logs
           WHERE user_id = ? AND reviewed_at < ? ORDER BY day DESC""", (user_id, end),
    ):
        if not streak and row["day"] != day.isoformat():
            day -= timedelta(days=1)
        if row["day"] != day.isoformat():
            break
        streak += 1
        day -= timedelta(days=1)
    return streak


@router.get("/analytics")
def review_analytics(conn: Db, user: Reviewer, days: Annotated[int, Query(ge=7, le=365)] = 90) -> ReviewAnalytics:
    now = datetime.now(UTC)
    today = study_day_start(now)
    start = utc_timestamp(today - timedelta(days=days - 1))
    end = utc_timestamp(today + timedelta(days=1))
    conn.execute("BEGIN")
    heatmap = conn.execute(
        f"""SELECT {LOCAL_REVIEW_DATE} AS date, count(*) AS count, count(*) FILTER (WHERE rating >= 2) AS retained
           FROM user_review_logs WHERE user_id = ? AND reviewed_at >= ? AND reviewed_at < ? GROUP BY date ORDER BY date""",
        (user.id, start, end),
    ).fetchall()
    total_reviews = sum(row["count"] for row in heatmap)
    retained = sum(row["retained"] for row in heatmap)
    states = conn.execute(
        f"""SELECT count(*) FILTER (WHERE {MASTERED_STATE}) AS total_mastered,
                   count(*) FILTER (WHERE {LEARNING_STATE}) AS total_learning,
                   count(*) FILTER (WHERE {MISTAKE_STATE}) AS total_mistakes
            FROM user_review_states r JOIN words w ON w.id = r.word_id {MISTAKE_HISTORY}
            WHERE r.user_id = ? AND {VISIBLE_WORD}""",
        (user.id, end, user.id, user.id),
    ).fetchone()
    _, new_goal, _ = _study_preferences(conn, user.id)
    return ReviewAnalytics(
        through_date=today.date(),
        heatmap=[dict(date=row["date"], count=row["count"]) for row in heatmap],
        deck_progress=_deck_progress(conn, user.id, now, new_goal),
        totals=dict(**dict(states), total_reviews_period=total_reviews, streak=_analytics_streak(conn, user.id, now, end),
                    retention_rate=100.0 * retained / total_reviews if total_reviews else 0.0),
    )
