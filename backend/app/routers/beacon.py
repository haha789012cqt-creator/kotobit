"""One short daily recall round, kept separate from FSRS and game XP."""

import sqlite3
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..auth import User, require_permission, study_day_start
from ..catalog import VISIBLE_WORD, word_details
from ..db import utc_timestamp
from ..schemas import MAX_SQLITE_INTEGER, Lang, WordDetail
from . import Db
from .review import ZAP_DAYS

router = APIRouter(prefix="/review/beacon", tags=["review"])
Learner = Annotated[User, Depends(require_permission("review.use"))]
Result = Literal["known", "helped", "missed"]


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_user_id: int = Field(gt=0, strict=True)
    word_id: int = Field(gt=0, le=MAX_SQLITE_INTEGER, strict=True)
    day: date
    revision: int = Field(ge=0, strict=True)
    request_id: str = Field(min_length=8, max_length=80, pattern="^[a-zA-Z0-9_-]+$")
    action: Literal["hint", "answer", "skip"]
    answer: str = Field(default="", max_length=400)


class Prompt(BaseModel):
    id: int
    lang: Lang
    meaning_zh: str
    last_day: date
    revision: int = 0
    hint: str | None = None
    result: Result | None = None
    fixed: bool = False
    answer: WordDetail | None = None


class DailyScore(BaseModel):
    day: date
    known: int
    total: int


class Board(BaseModel):
    day: date
    warmup: bool
    items: list[Prompt]
    week: list[DailyScore]


def _now() -> datetime:
    return datetime.now(UTC)


def _check(user: User, expected: int | None) -> None:
    if expected is not None and expected != user.id:
        raise HTTPException(409, "Practice account changed")
    if "vocab.read" not in user.permissions:
        raise HTTPException(403, "Permission denied")


def _normalized(raw: str, lang: Lang) -> str:
    raw = unicodedata.normalize("NFKC", raw).casefold().replace("’", "'")
    if lang == "ja":
        return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in raw if not c.isspace())
    return " ".join(raw.split())


def matches(raw: str, text: str, reading: str, lang: Lang) -> bool:
    value = _normalized(raw, lang)
    return bool(value) and (
        value == _normalized(text, lang) or (lang == "ja" and value == _normalized(reading, lang))
    )


def _hint(row: sqlite3.Row) -> str:
    spelling = (row["reading"] if row["lang"] == "ja" else "") or row["text"]
    return "  ".join((part[0] if len(part) > 1 else "·") + "＿" * (len(part) - 1) for part in spelling.split())


def _candidates(db: Db, owner: int, midnight: datetime) -> list[sqlite3.Row]:
    """Prefer yesterday, then less recently tested words. Never mix in today's practice."""
    start = utc_timestamp(midnight)
    rows = db.execute(
        f"""SELECT w.*, date(substr(r.last_review_at,1,19), '+8 hours') AS last_day
            FROM user_review_states r JOIN words w ON w.id=r.word_id
            WHERE r.user_id=? AND {VISIBLE_WORD} AND r.state > 0 AND r.last_review_at IS NOT NULL
              AND NOT (r.state=2 AND r.stability=?) AND trim(w.meaning_zh)<>''
              AND r.last_review_at < ?
            ORDER BY r.last_review_at >= ?,
                CASE WHEN r.last_review_at >= ? THEN 0 ELSE 1 END,
                (SELECT max(day) FROM user_beacon b WHERE b.user_id=r.user_id AND b.word_id=w.id),
                r.lapses DESC, r.difficulty DESC, r.last_review_at DESC, w.id LIMIT 5""",
        (
            owner,
            owner,
            ZAP_DAYS,
            utc_timestamp(midnight + timedelta(days=1)),
            start,
            utc_timestamp(midnight - timedelta(days=1)),
        ),
    ).fetchall()
    delayed = [r for r in rows if r["last_day"] != midnight.date().isoformat()]
    return delayed or rows


def _saved(db: Db, owner: int, day: str) -> list[sqlite3.Row]:
    return db.execute(
        f"""SELECT w.*, b.last_day, b.hinted, b.result, b.fixed, b.revision, b.request_id
            FROM user_beacon b JOIN words w ON w.id=b.word_id
            WHERE b.user_id=? AND b.day=? AND {VISIBLE_WORD} ORDER BY b.position""",
        (owner, day, owner),
    ).fetchall()


def _board(db: Db, owner: int, midnight: datetime) -> Board:
    today = midnight.date()
    start = today - timedelta(days=6)
    rows = _saved(db, owner, today.isoformat())
    saved = bool(rows)
    if not saved:
        rows = _candidates(db, owner, midnight)
    answers = word_details(db, [r for r in rows if saved and r["result"]], owner)
    by_id = {w["id"]: w for w in answers}
    items = [
        Prompt(
            id=r["id"],
            lang=r["lang"],
            meaning_zh=r["meaning_zh"],
            last_day=r["last_day"],
            revision=r["revision"] if saved else 0,
            hint=_hint(r) if saved and r["hinted"] else None,
            result=r["result"] if saved else None,
            fixed=bool(saved and r["fixed"]),
            answer=by_id.get(r["id"]),
        )
        for r in rows
    ]
    counts = {
        row["day"]: row
        for row in db.execute(
            f"""SELECT day, count(*) AS total, sum(result='known') AS known
            FROM user_beacon b JOIN words w ON w.id=b.word_id
            WHERE b.user_id=? AND b.day BETWEEN ? AND ? AND b.last_day < b.day
            AND b.result IS NOT NULL AND {VISIBLE_WORD} GROUP BY day""",
            (owner, start.isoformat(), today.isoformat(), owner),
        )
    }
    week = []
    for i in range(7):
        day = start + timedelta(days=i)
        count = counts.get(day.isoformat())
        week.append(
            DailyScore(day=day, total=count["total"] if count else 0, known=count["known"] if count else 0)
        )
    return Board(day=today, warmup=bool(items and items[0].last_day == today), items=items, week=week)


@router.get("")
def read_board(conn: Db, user: Learner, expected_user_id: int | None = None) -> Board:
    _check(user, expected_user_id)
    conn.execute("BEGIN")
    return _board(conn, user.id, study_day_start(_now()))


@router.post("")
def answer(payload: Attempt, conn: Db, user: Learner) -> Board:
    _check(user, payload.expected_user_id)
    if payload.action == "answer" and not payload.answer.strip():
        raise HTTPException(422, "请先写下你的答案。")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        midnight = study_day_start(_now())
        if midnight.date() != payload.day:
            raise HTTPException(409, "新的一天开始了，请载入今天的挑战。")
        day = payload.day.isoformat()
        rows = _saved(conn, user.id, day)
        if not rows:
            conn.executemany(
                "INSERT INTO user_beacon(user_id,day,word_id,position,last_day) VALUES (?,?,?,?,?)",
                [
                    (user.id, day, row["id"], i, row["last_day"])
                    for i, row in enumerate(_candidates(conn, user.id, midnight))
                ],
            )
            rows = _saved(conn, user.id, day)
        item = next((r for r in rows if r["id"] == payload.word_id), None)
        if item is None:
            raise HTTPException(409, "词条已变化，请重新载入。")
        if item["request_id"] == payload.request_id:
            return _board(conn, user.id, midnight)
        result, fixed, hinted = item["result"], item["fixed"], item["hinted"]
        if (
            item["revision"] != payload.revision
            or fixed
            or result == "known"
            or (result and payload.action != "answer")
            or (hinted and payload.action == "hint")
        ):
            raise HTTPException(409, "此题已更新，请同步最新进度。")
        if payload.action == "hint":
            hinted = 1
        else:
            correct = payload.action == "answer" and matches(
                payload.answer, item["text"], item["reading"] or "", item["lang"]
            )
            if result:
                fixed = int(correct)
            else:
                result = ("helped" if hinted else "known") if correct else "missed"
        conn.execute(
            """UPDATE user_beacon SET hinted=?, result=?, fixed=?, request_id=?, revision=revision+1
               WHERE user_id=? AND day=? AND word_id=?""",
            (hinted, result, fixed, payload.request_id, user.id, day, payload.word_id),
        )
        return _board(conn, user.id, midnight)
