"""Private word notes and rating history. The shared catalog never receives notebook text."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from ..auth import User, require_permission
from ..catalog import VISIBLE_WORD, visible_word
from ..db import utc_timestamp
from ..fsrs import REVIEW
from ..schemas import Lang
from . import CredentialRoute, Db, PageLimit, PageOffset, WordId
from .review import SQLITE_LOWER, ZAP_DAYS, _check_round_owner


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/review/notes",
    tags=["review"],
    route_class=CredentialRoute,
    dependencies=[Depends(private_response)],
)
Learner = Annotated[User, Depends(require_permission("review.use"))]


class NoteEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_user_id: int = Field(gt=0)
    version: int = Field(ge=0)
    text: str = Field(max_length=1000)


class Note(BaseModel):
    text: str = ""
    version: int = 0
    updated_at: str | None = None


class Event(BaseModel):
    rating: int
    reviewed_at: str


class History(BaseModel):
    note: Note
    total: int
    wrong: int
    due_at: str | None
    due_now: bool
    marked: bool
    reviews: list[Event]


class Entry(BaseModel):
    id: int
    text: str
    lang: Lang
    reading: str
    body: str
    updated_at: str


class Page(BaseModel):
    items: list[Entry]
    total: int


def _current(conn: Db, owner: int, word_id: int) -> Note:
    if visible_word(conn, word_id, owner) is None:
        raise HTTPException(404, "Word not found")
    row = conn.execute(
        "SELECT body AS text, version,updated_at FROM user_word_notes WHERE user_id=? AND word_id=?",
        (owner, word_id),
    ).fetchone()
    return Note(**dict(row)) if row else Note()


class NoteSearch(BaseModel):
    expected_user_id: int | None = None
    lang: Lang | None = None
    offset: int = Field(default=0, ge=0, le=2**63 - 1)
    limit: int = Field(default=12, ge=1, le=100)
    q: str = Field(default="", max_length=200)


@router.get("")
def notes(
    conn: Db,
    user: Learner,
    expected_user_id: int | None = None,
    lang: Lang | None = None,
    limit: PageLimit = 12,
    offset: PageOffset = 0,
) -> Page:
    return search(
        conn, user, NoteSearch(expected_user_id=expected_user_id, lang=lang, limit=limit, offset=offset)
    )


@router.post("/search")
def search(conn: Db, user: Learner, criteria: NoteSearch) -> Page:
    # Personal search text belongs in the request body, out of URLs and access logs.
    _check_round_owner(user, criteria.expected_user_id)
    lang, q = criteria.lang, criteria.q
    limit, offset = criteria.limit, criteria.offset
    conn.execute("BEGIN")
    filters = f"""FROM user_word_notes n JOIN words w ON w.id=n.word_id
                WHERE n.user_id=? AND n.body<>'' AND {VISIBLE_WORD}"""
    params: list[int | str] = [user.id, user.id]
    if lang:
        filters += " AND w.lang=?"
        params.append(lang)
    if q.strip():
        filters += " AND (instr(lower(w.text),?) OR instr(lower(w.reading),?) OR instr(lower(n.body),?))"
        params.extend([q.strip().translate(SQLITE_LOWER)] * 3)
    total = conn.execute("SELECT count(*) " + filters, params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT w.id, w.lang, w.text, coalesce(w.reading,'') AS reading, n.body,n.updated_at
        {filters} ORDER BY n.updated_at DESC,n.word_id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    )
    return Page(total=total, items=[Entry(**dict(r)) for r in rows])


@router.get("/{word_id}")
def history(conn: Db, user: Learner, word_id: WordId, expected_user_id: int | None = None) -> History:
    _check_round_owner(user, expected_user_id)
    conn.execute("BEGIN")
    args = (user.id, word_id)
    note = _current(conn, *args)
    tables = "FROM user_review_logs WHERE user_id=? AND word_id=?"
    total, wrong = conn.execute("SELECT count(*), count(*) FILTER (WHERE rating=1) " + tables, args).fetchone()
    rows = conn.execute(f"SELECT rating,reviewed_at {tables} ORDER BY reviewed_at DESC,id DESC LIMIT 12", args)
    state = conn.execute(
        "SELECT state, stability, due_at FROM user_review_states WHERE user_id=? AND word_id=?", args
    ).fetchone()
    marked = bool(state and state["state"] == REVIEW and state["stability"] == ZAP_DAYS)
    return History(
        note=note,
        total=total,
        wrong=wrong,
        marked=marked,
        due_now=bool(state and state["state"] > 0 and not marked and state["due_at"] <= utc_timestamp()),
        due_at=state["due_at"] if state and not marked else None,
        reviews=[Event(**dict(r)) for r in rows],
    )


@router.put("/{word_id}")
def save(conn: Db, user: Learner, word_id: WordId, edit: NoteEdit) -> Note:
    _check_round_owner(user, edit.expected_user_id)
    body = edit.text.strip()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _current(conn, user.id, word_id)
        if body == current.text:
            return current
        if edit.version != current.version:
            raise HTTPException(409, "这条笔记已在别处更新，请对照最新内容后再保存。")
        # Keep a version even on clear, so an old tab cannot silently resurrect deleted notes.
        result = Note(text=body, version=current.version + 1, updated_at=utc_timestamp())
        conn.execute(
            """INSERT INTO user_word_notes(user_id,word_id,body,version,updated_at) VALUES (?,?,?,?,?)
                        ON CONFLICT(user_id,word_id) DO UPDATE SET body=excluded.body,
                        version=excluded.version,updated_at=excluded.updated_at""",
            (user.id, word_id, result.text, result.version, result.updated_at),
        )
        return result
