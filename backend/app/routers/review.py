import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ..auth import User, require_permission
from ..catalog import VISIBLE_DECK, VISIBLE_WORD, JsonObject, new_review_state, visible_word, word_details
from ..db import utc_timestamp
from ..fsrs import NEW, REVIEW, preview_intervals, schedule_review
from ..schemas import MAX_SQLITE_INTEGER, Lang, QuizCard, ReviewCard, ReviewSubmit
from . import Db, PageLimit

router = APIRouter(prefix="/review", tags=["review"])
MASTERED_STABILITY_DAYS = 21
Reviewer = Annotated[User, Depends(require_permission("review.use"))]


def _queue_words(
    conn: sqlite3.Connection, user_id: int, now: datetime, deck_id: str | None, lang: Lang | None, limit: int,
) -> list[sqlite3.Row]:
    sql = "SELECT w.* FROM words w LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?"
    if deck_id is not None:
        sql += " JOIN deck_words dw ON dw.word_id = w.id JOIN decks d ON d.id = dw.deck_id"
    sql += f" WHERE (coalesce(r.state, 0) = 0 OR r.due_at <= ?) AND {VISIBLE_WORD}"
    params = [user_id, utc_timestamp(now), user_id]
    if deck_id is not None:
        sql += f" AND dw.deck_id = ? AND {VISIBLE_DECK}"
        params.extend((deck_id, user_id))
    if lang:
        sql += " AND w.lang = ?"
        params.append(lang)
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


def _custom_words(conn: sqlite3.Connection, user_id: int, word_ids: str) -> list[sqlite3.Row]:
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
    rows = {row["id"]: row for row in conn.execute(
        f"SELECT w.* FROM words w WHERE w.id IN ({placeholders}) AND {VISIBLE_WORD}", (*ids, user_id),
    )}
    return [rows[word_id] for word_id in ids if word_id in rows]


def _distractors(conn: sqlite3.Connection, card: JsonObject, user_id: int, deck_id: str | None) -> list[JsonObject]:
    params = [card["lang"], card["id"], card["text"], card["meaning_zh"], user_id]
    priority = ""
    if deck_id is not None:
        priority = ("w.id IN (SELECT dw.word_id FROM deck_words dw JOIN decks d ON d.id = dw.deck_id "
                    f"WHERE dw.deck_id = ? AND {VISIBLE_DECK}) DESC, ")
        params.extend((deck_id, user_id))
    return [dict(row) for row in conn.execute(
        f"""SELECT w.id AS word_id, w.text, coalesce(w.reading, '') AS reading, w.meaning_zh
            FROM words w WHERE w.lang = ? AND w.id <> ? AND lower(w.text) <> lower(?)
            AND w.meaning_zh <> ? AND {VISIBLE_WORD} ORDER BY {priority}random() LIMIT 3""", params,
    )]


@router.get("/quiz", response_model=list[QuizCard])
def review_quiz(
    conn: Db, user: Reviewer, deck_id: str | None = None, lang: Lang | None = None, limit: PageLimit = 15,
    word_ids: str | None = None,
) -> list[JsonObject]:
    now = datetime.now(UTC)
    conn.execute("BEGIN")
    rows = (_custom_words(conn, user.id, word_ids) if word_ids is not None
            else _queue_words(conn, user.id, now, deck_id, lang, limit))
    cards = _review_cards(conn, rows, user.id, now)
    for card in cards:
        card["distractors"] = _distractors(conn, card, user.id, deck_id)
    return cards


@router.post("/submit")
def submit_review(payload: ReviewSubmit, conn: Db, user: Reviewer) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        word = visible_word(conn, payload.word_id, user.id)
        if word is None:
            raise HTTPException(404, "Word not found")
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
        conn.execute("INSERT INTO user_review_logs (user_id, word_id, rating, reviewed_at) VALUES (?, ?, ?, ?)",
                     (user.id, payload.word_id, payload.rating, result["last_review_at"]))
    return dict(result, word_id=payload.word_id, interval_previews=preview_intervals(result, now))


@router.get("/stats")
def review_stats(conn: Db, user: Reviewer) -> dict[str, int]:
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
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
    current_day = now.date() - timedelta(days=int(not today_reviewed))
    for row in conn.execute(
        f"SELECT DISTINCT substr(reviewed_at, 1, 10) AS day {logs} AND reviewed_at < ? ORDER BY day DESC",
        (user.id, user.id, tomorrow),
    ):
        if row["day"] != current_day.isoformat():
            break
        streak += 1
        current_day -= timedelta(days=1)
    return {"today_reviewed": today_reviewed, "due_count": due, "mastered_count": mastered, "streak": streak}
