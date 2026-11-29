import json
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..auth import User, require_permission
from ..catalog import VISIBLE_DECK, VISIBLE_WORD
from ..db import utc_timestamp
from ..fsrs import LEARNING, NEW, RELEARNING
from ..schemas import (
    MAX_SQLITE_INTEGER, Lang, ReadingContent, ReadingGenerateRequest, ReadingPassageDetail, ReadingPassagePage,
    ReadingPassageSummary, ReadingPatchRequest, ReadingQuestion, ReadingQuestionResult, ReadingSourceKind,
    ReadingSubmitRequest, ReadingSubmitResult, ReadingTargetWord,
)
from . import Db, PageLimit, PageOffset
from .ai import _from_llm

router = APIRouter(prefix="/reading", tags=["reading"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
ReadingAdmin = Annotated[User, Depends(require_permission("admin.access"))]
PassageId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]
PassageScope = Literal["all", "mine", "public"]
PASSAGE_VISIBILITY = "(user_id = ? OR is_public = 1)"
SUMMARY_FIELDS = """id, user_id, lang, deck_id, deck_name, style, length, difficulty, topic, title, title_zh,
                    source_kind, source_label, target_words_json, last_score, last_total, is_public,
                    created_at, updated_at"""


def _pick_words(
    conn: sqlite3.Connection, user_id: int, payload: ReadingGenerateRequest,
) -> tuple[list[ReadingTargetWord], str]:
    deck_name = ""
    join = ""
    filters = f"w.lang = ? AND {VISIBLE_WORD}"
    params: list[str | int] = [payload.lang, user_id]
    order = "w.id"
    if payload.deck_id:
        deck = conn.execute(f"SELECT name FROM decks d WHERE d.id = ? AND {VISIBLE_DECK}",
                            (payload.deck_id, user_id)).fetchone()
        if deck is None:
            raise HTTPException(404, "Deck not found")
        deck_name = deck["name"]
        join = " JOIN deck_words dw ON dw.word_id = w.id"
        filters += " AND dw.deck_id = ?"
        params.append(payload.deck_id)
        order = "dw.sort_order, w.id"

    columns = "w.id AS word_id, w.text, coalesce(w.reading, '') AS reading, w.meaning_zh"
    select = f"SELECT {columns} FROM words w{join}"
    if payload.selection_mode == "custom":
        ids = payload.word_ids or []
        placeholders = ",".join("?" for _ in ids)
        rows = {row["word_id"]: row for row in conn.execute(
            f"{select} WHERE {filters} AND w.id IN ({placeholders})", (*params, *ids),
        )}
        if len(rows) < 2:
            raise HTTPException(422, "Not enough matching words in this scope")
        if len(rows) != len(ids):
            raise HTTPException(422, "All custom words must be visible and match the requested language and deck")
        selected = [rows[word_id] for word_id in ids]
    elif payload.selection_mode == "range":
        selected = conn.execute(
            f"""SELECT * FROM ({select} WHERE {filters} ORDER BY {order} LIMIT ? OFFSET ?)
                ORDER BY random() LIMIT ?""",
            (*params, payload.range_end - payload.range_start, payload.range_start, payload.word_count),
        ).fetchall()
    elif payload.selection_mode == "deck_random":
        selected = conn.execute(f"{select} WHERE {filters} ORDER BY random() LIMIT ?",
                                (*params, payload.word_count)).fetchall()
    else:
        selected = conn.execute(
            f"""{select} LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?
                WHERE {filters}
                ORDER BY CASE
                    WHEN r.state IN (?, ?) OR r.lapses > 0 OR (r.state <> ? AND r.due_at <= ?) THEN 0
                    WHEN coalesce(r.state, ?) = ? THEN 1 ELSE 2 END, random()
                LIMIT ?""",
            (user_id, *params, LEARNING, RELEARNING, NEW, utc_timestamp(), NEW, NEW, payload.word_count),
        ).fetchall()
    if len(selected) < 2:
        raise HTTPException(422, "Not enough matching words in this scope")
    return [ReadingTargetWord.model_validate(dict(row)) for row in selected], deck_name


def _scoped_words(
    conn: sqlite3.Connection, user_id: int, payload: ReadingGenerateRequest,
) -> tuple[list[ReadingTargetWord], str]:
    with conn:
        conn.execute("BEGIN")
        return _pick_words(conn, user_id, payload)


def _private_progress(record: dict, viewer_id: int) -> None:
    if record["user_id"] != viewer_id:
        record.update(last_answers=None, last_score=None, last_total=None)


def _detail(row: sqlite3.Row, viewer_id: int) -> ReadingPassageDetail:
    record = dict(row)
    for field in ("target_word_ids", "target_words", "segments", "questions", "last_answers"):
        raw = record.pop(f"{field}_json")
        record[field] = json.loads(raw) if raw is not None else None
    record.update(target_word_count=len(record["target_words"]), question_count=len(record["questions"]))
    _private_progress(record, viewer_id)
    return ReadingPassageDetail.model_validate(record)


def _save_passage(
    conn: sqlite3.Connection, user_id: int, payload: ReadingGenerateRequest, deck_name: str,
    words: list[ReadingTargetWord], content: ReadingContent,
) -> ReadingPassageDetail:
    now = utc_timestamp()
    passage = content.model_dump()
    with conn:
        row = conn.execute(
            """INSERT INTO reading_passages (
                user_id, lang, deck_id, deck_name, style, length, difficulty, topic, title, title_zh,
                target_word_ids_json, target_words_json, segments_json, questions_json, source_kind, source_label,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ai', '', ?, ?) RETURNING *""",
            (user_id, payload.lang, payload.deck_id or "", deck_name, payload.style, payload.length, payload.difficulty,
             payload.topic, content.title, content.title_zh, json.dumps([word.word_id for word in words]),
             json.dumps([word.model_dump() for word in words], ensure_ascii=False),
             json.dumps(passage["segments"], ensure_ascii=False), json.dumps(passage["questions"], ensure_ascii=False),
             now, now),
        ).fetchone()
        return _detail(row, user_id)


@router.post("/generate", dependencies=[Depends(require_permission("ai.story"))])
async def generate(payload: ReadingGenerateRequest, conn: Db, user: Reader) -> ReadingPassageDetail:
    words, deck_name = await run_in_threadpool(_scoped_words, conn, user.id, payload)

    async def generate_and_save() -> ReadingPassageDetail:
        content = await llm.generate_reading_passage(words, payload, deck_name)
        return await run_in_threadpool(_save_passage, conn, user.id, payload, deck_name, words, content)

    return await _from_llm(conn, user, "reading", generate_and_save)


@router.get("")
def list_passages(
    conn: Db, user: Reader, lang: Lang | None = None, deck_id: str | None = None,
    scope: PassageScope = "all", source_kind: ReadingSourceKind | None = None,
    limit: PageLimit = 30, offset: PageOffset = 0,
) -> ReadingPassagePage:
    filters = {"all": PASSAGE_VISIBILITY, "mine": "user_id = ?", "public": "is_public = 1"}[scope]
    params: list[str | int] = [] if scope == "public" else [user.id]
    if lang is not None:
        filters += " AND lang = ?"
        params.append(lang)
    if deck_id is not None:
        filters += " AND deck_id = ?"
        params.append(deck_id)
    if source_kind is not None:
        filters += " AND source_kind = ?"
        params.append(source_kind)
    conn.execute("BEGIN")
    total = conn.execute(f"SELECT count(*) FROM reading_passages WHERE {filters}", params).fetchone()[0]
    items = []
    for row in conn.execute(
        f"""SELECT {SUMMARY_FIELDS}, json_array_length(questions_json) AS question_count
            FROM reading_passages WHERE {filters} ORDER BY id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    ):
        record = dict(row)
        record["target_words"] = json.loads(record.pop("target_words_json"))
        record["target_word_count"] = len(record["target_words"])
        _private_progress(record, user.id)
        items.append(ReadingPassageSummary.model_validate(record))
    return ReadingPassagePage(items=items, total=total)


def _visible_passage(conn: sqlite3.Connection, passage_id: int, user_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM reading_passages WHERE id = ? AND {PASSAGE_VISIBILITY}",
                       (passage_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Passage not found")
    return row


@router.get("/{passage_id}")
def get_passage(passage_id: PassageId, conn: Db, user: Reader) -> ReadingPassageDetail:
    return _detail(_visible_passage(conn, passage_id, user.id), user.id)


def _grade(passage_id: int, questions: list[ReadingQuestion], answers: dict[str, int]) -> ReadingSubmitResult:
    choice_counts = {question.id: len(question.options) for question in questions}
    if any(index >= choice_counts.get(question_id, 0) for question_id, index in answers.items()):
        raise HTTPException(422, "Answers must reference valid questions and option indexes")
    results = [
        ReadingQuestionResult(question_id=question.id, chosen_index=answers.get(question.id),
                              correct_index=question.answer_index, is_correct=answers.get(question.id) == question.answer_index,
                              explanation_zh=question.explanation_zh)
        for question in questions
    ]
    return ReadingSubmitResult(passage_id=passage_id, score=sum(result.is_correct for result in results),
                               total=len(results), results=results)


@router.post("/{passage_id}/submit")
def submit(passage_id: PassageId, payload: ReadingSubmitRequest, conn: Db, user: Reader) -> ReadingSubmitResult:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _visible_passage(conn, passage_id, user.id)
        questions = [ReadingQuestion.model_validate(question) for question in json.loads(row["questions_json"])]
        report = _grade(passage_id, questions, payload.answers)
        if row["user_id"] == user.id:
            conn.execute(
                """UPDATE reading_passages SET last_answers_json = ?, last_score = ?, last_total = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (json.dumps(payload.answers, ensure_ascii=False), report.score, report.total, utc_timestamp(),
                 passage_id, user.id),
            )
        return report


@router.patch("/{passage_id}")
def set_public(passage_id: PassageId, payload: ReadingPatchRequest, conn: Db, user: ReadingAdmin) -> ReadingPassageDetail:
    with conn:
        row = conn.execute("UPDATE reading_passages SET is_public = ?, updated_at = ? WHERE id = ? RETURNING *",
                           (int(payload.is_public), utc_timestamp(), passage_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Passage not found")
        return _detail(row, user.id)


@router.delete("/{passage_id}", status_code=204)
def delete_passage(passage_id: PassageId, conn: Db, user: Reader) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not user.can_admin and _visible_passage(conn, passage_id, user.id)["user_id"] != user.id:
            raise HTTPException(403, "Permission denied")
        if conn.execute("DELETE FROM reading_passages WHERE id = ?", (passage_id,)).rowcount == 0:
            raise HTTPException(404, "Passage not found")
    return Response(status_code=204)
