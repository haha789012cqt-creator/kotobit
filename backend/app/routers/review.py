from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException

from ..catalog import JsonObject, word_details
from ..db import utc_timestamp
from ..fsrs import NEW, REVIEW, preview_intervals, schedule_review
from ..schemas import Lang, ReviewCard, ReviewSubmit
from . import Db, PageLimit

router = APIRouter(prefix="/review", tags=["review"])
MASTERED_STABILITY_DAYS = 21


@router.get("/queue", response_model=list[ReviewCard])
def review_queue(conn: Db, deck_id: str | None = None, lang: Lang | None = None, limit: PageLimit = 20) -> list[JsonObject]:
    now = datetime.now(UTC)
    sql = "SELECT w.* FROM words w JOIN review_states r ON r.word_id = w.id"
    if deck_id is not None:
        sql += " JOIN deck_words dw ON dw.word_id = w.id"
    sql += " WHERE (r.state = 0 OR r.due_at <= ?)"
    params = [utc_timestamp(now)]
    if deck_id is not None:
        sql += " AND dw.deck_id = ?"
        params.append(deck_id)
    if lang:
        sql += " AND w.lang = ?"
        params.append(lang)
    position = "dw.sort_order, " if deck_id is not None else ""
    conn.execute("BEGIN")
    rows = conn.execute(
        f"{sql} ORDER BY r.state = 0, CASE WHEN r.state <> 0 THEN r.due_at END, {position}w.id LIMIT ?",
        (*params, limit),
    ).fetchall()
    cards = word_details(conn, rows)
    for card in cards:
        card["interval_previews"] = preview_intervals(card["review_state"], now)
    return cards


@router.post("/submit")
def submit_review(payload: ReviewSubmit, conn: Db) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM review_states WHERE word_id = ?", (payload.word_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Word not found")
        now = datetime.now(UTC)
        result = schedule_review(dict(row), payload.rating, now)
        conn.execute(
            """UPDATE review_states SET state = :state, stability = :stability, difficulty = :difficulty,
               reps = :reps, lapses = :lapses, last_review_at = :last_review_at, due_at = :due_at
               WHERE word_id = :word_id""", dict(result, word_id=payload.word_id),
        )
        conn.execute("INSERT INTO review_logs (word_id, rating, reviewed_at) VALUES (?, ?, ?)",
                     (payload.word_id, payload.rating, result["last_review_at"]))
    return dict(result, word_id=payload.word_id, interval_previews=preview_intervals(result, now))


@router.get("/stats")
def review_stats(conn: Db) -> dict[str, int]:
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    conn.execute("BEGIN")
    today_reviewed = conn.execute(
        "SELECT count(*) FROM review_logs WHERE reviewed_at >= ? AND reviewed_at < ?",
        (utc_timestamp(today_start), utc_timestamp(today_start + timedelta(days=1))),
    ).fetchone()[0]
    due = conn.execute("SELECT count(*) FROM review_states WHERE state <> ? AND due_at <= ?",
                       (NEW, utc_timestamp(now))).fetchone()[0]
    mastered = conn.execute("SELECT count(*) FROM review_states WHERE state = ? AND stability >= ?",
                            (REVIEW, MASTERED_STABILITY_DAYS)).fetchone()[0]
    streak = 0
    current_day = now.date() - timedelta(days=int(not today_reviewed))
    for row in conn.execute(
        "SELECT DISTINCT substr(reviewed_at, 1, 10) AS day FROM review_logs WHERE reviewed_at < ? ORDER BY day DESC",
        (utc_timestamp(today_start + timedelta(days=1)),),
    ):
        if row["day"] != current_day.isoformat():
            break
        streak += 1
        current_day -= timedelta(days=1)
    return {"today_reviewed": today_reviewed, "due_count": due, "mastered_count": mastered, "streak": streak}
