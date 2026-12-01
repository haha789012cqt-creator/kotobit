import json
import re
import sqlite3
from bisect import bisect_right
from itertools import batched
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..auth import User, require_permission
from ..catalog import VISIBLE_DECK, VISIBLE_WORD
from ..db import utc_timestamp
from ..fsrs import LEARNING, NEW, RELEARNING
from ..schemas import (
    MAX_SQLITE_INTEGER, Lang, ReadingContent, ReadingGenerateQuestionsRequest, ReadingGenerateRequest,
    ReadingImportTextRequest, ReadingLength, ReadingPassageDetail, ReadingPassagePage, ReadingPassageSummary,
    ReadingPatchRequest, ReadingQuestion, ReadingQuestionResult, ReadingSegment, ReadingSourceKind, ReadingSubmitRequest,
    ReadingSubmitResult, ReadingTargetWord,
)
from . import Db, PageLimit, PageOffset
from .ai import _from_llm

router = APIRouter(prefix="/reading", tags=["reading"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
ReadingAdmin = Annotated[User, Depends(require_permission("admin.access"))]
PassageId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]
PassageScope = Literal["all", "mine", "public", "studied"]
PASSAGE_VISIBILITY = "(user_id = ? OR is_public = 1)"
SUMMARY_FIELDS = """id, user_id, lang, deck_id, deck_name, style, length, difficulty, topic, title, title_zh,
                    source_kind, source_label, target_words_json, last_score, last_total, is_public,
                    created_at, updated_at"""
TTS_SEGMENT_LIMIT = 480
MAX_IMPORT_SEGMENTS = 40
ENGLISH_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
COMMON_ENGLISH_WORDS = frozenset("about after also been could first from have into just like more most only other "
                                 "over said some than that their them then there these they this very want were "
                                 "what when which will with would your".split())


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


def _attempts(conn: sqlite3.Connection, viewer_id: int, passage_ids: list[int]) -> dict[int, sqlite3.Row]:
    if not passage_ids:
        return {}
    placeholders = ",".join("?" for _ in passage_ids)
    return {row["passage_id"]: row for row in conn.execute(
        f"""SELECT a.passage_id,a.answers_json,a.score,a.total FROM reading_quiz_attempts a
            JOIN reading_passages p ON p.id = a.passage_id AND p.quiz_revision = a.revision
            WHERE a.user_id = ? AND p.id IN ({placeholders})""", (viewer_id, *passage_ids),
    )}


def _private_progress(record: dict, attempt: sqlite3.Row | None) -> None:
    record["last_score"] = attempt["score"] if attempt else None
    record["last_total"] = attempt["total"] if attempt else None
    if "last_answers" in record:
        record["last_answers"] = json.loads(attempt["answers_json"]) if attempt else None


def _detail(conn: sqlite3.Connection, row: sqlite3.Row, viewer_id: int) -> ReadingPassageDetail:
    record = dict(row)
    window = record.pop("episode_window_json")
    record["episode_window"] = json.loads(window) if window else None
    record["has_episode"] = bool(window)
    for field in ("target_word_ids", "target_words", "segments", "questions", "last_answers"):
        raw = record.pop(f"{field}_json")
        record[field] = json.loads(raw) if raw is not None else None
    record.update(target_word_count=len(record["target_words"]), question_count=len(record["questions"]))
    _private_progress(record, _attempts(conn, viewer_id, [row["id"]]).get(row["id"]))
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
        return _detail(conn, row, user_id)


@router.post("/generate", dependencies=[Depends(require_permission("ai.story"))])
async def generate(payload: ReadingGenerateRequest, conn: Db, user: Reader) -> ReadingPassageDetail:
    words, deck_name = await run_in_threadpool(_scoped_words, conn, user.id, payload)

    async def generate_and_save() -> ReadingPassageDetail:
        content = await llm.generate_reading_passage(words, payload, deck_name)
        return await run_in_threadpool(_save_passage, conn, user.id, payload, deck_name, words, content)

    return await _from_llm(conn, user, "reading", generate_and_save)


def _tts_chunks(text: str, *, min_break: int = 1) -> list[str]:
    boundaries = [match.end() for match in llm.READING_SENTENCE_END.finditer(text)]
    chunks = []
    start = 0
    while len(text) - start > TTS_SEGMENT_LIMIT:
        end = start + TTS_SEGMENT_LIMIT
        previous_boundary = bisect_right(boundaries, end) - 1
        if previous_boundary >= 0 and boundaries[previous_boundary] >= start + min_break:
            end = boundaries[previous_boundary]
        else:
            space = text.rfind(" ", start + min_break, end + 1)
            if space >= 0:
                end = space
        chunks.append(text[start:end])
        start = end + int(text[end] == " ")
    if start < len(text):
        chunks.append(text[start:])
    return chunks


def _import_segments(text: str) -> list[ReadingSegment]:
    lines = [clean for line in text.splitlines() if (clean := " ".join(line.split()))]
    chunks = [chunk for line in lines for chunk in _tts_chunks(line)]
    if len(chunks) > MAX_IMPORT_SEGMENTS:
        chunks = _tts_chunks(" ".join(lines), min_break=320)
    return [ReadingSegment(index=index, speaker="", voice_gender="female", text=chunk, translation_zh="")
            for index, chunk in enumerate(chunks)]


def _import_length(lang: Lang, text: str) -> ReadingLength:
    count = len(ENGLISH_WORD.findall(text)) if lang == "en" else sum(not char.isspace() for char in text)
    short, medium, long = (180, 360, 560) if lang == "en" else (350, 700, 1200)
    if count <= short:
        return "short"
    if count <= medium:
        return "medium"
    return "long" if count <= long else "extra_long"


def _import_targets(conn: sqlite3.Connection, user_id: int, lang: Lang, segments: list[ReadingSegment]) -> list[ReadingTargetWord]:
    text = "\n".join(segment.text for segment in segments)
    select = f"""SELECT w.id AS word_id, w.text, coalesce(w.reading, '') AS reading, w.meaning_zh
                 FROM words w WHERE w.lang = ? AND {VISIBLE_WORD}"""
    if lang == "ja":
        rows = conn.execute(
            f"""{select} AND length(w.text) >= 2 AND instr(?, w.text) > 0
                ORDER BY length(w.text) DESC, w.id""", (lang, user_id, text),
        )
    else:
        tokens = dict.fromkeys(token for token in ENGLISH_WORD.findall(text.lower())
                               if len(token) >= 4 and token not in COMMON_ENGLISH_WORDS)
        matches = []
        for batch in batched(tokens, 400):
            placeholders = ",".join("?" for _ in batch)
            matches.extend(conn.execute(f"{select} AND lower(w.text) IN ({placeholders})", (lang, user_id, *batch)))
        rows = sorted(matches, key=lambda row: (-len(row["text"]), row["word_id"]))
    targets = {}
    for row in rows:
        term = row["text"].lower() if lang == "en" else row["text"]
        if term not in targets:
            targets[term] = ReadingTargetWord.model_validate(dict(row))
        if len(targets) == 12:
            break
    return list(targets.values())


@router.post("/import-text")
def import_text(payload: ReadingImportTextRequest, conn: Db, user: Reader) -> ReadingPassageDetail:
    if len(payload.text.strip()) < 20:
        raise HTTPException(422, "Text must contain at least 20 characters after trimming")
    segments = _import_segments(payload.text)
    length = _import_length(payload.lang, payload.text)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        words = _import_targets(conn, user.id, payload.lang, segments)
        now = utc_timestamp()
        row = conn.execute(
            """INSERT INTO reading_passages(user_id, lang, title, title_zh, style, length, source_kind, source_label,
                   target_word_ids_json, target_words_json, segments_json, questions_json, is_public, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'custom', ?, ?, ?, ?, '[]', 0, ?, ?) RETURNING *""",
            (user.id, payload.lang, payload.title, payload.title_zh, payload.style, length, payload.source_label,
             json.dumps([word.word_id for word in words]), json.dumps([word.model_dump() for word in words], ensure_ascii=False),
             json.dumps([segment.model_dump() for segment in segments], ensure_ascii=False), now, now),
        ).fetchone()
        return _detail(conn, row, user.id)


@router.get("")
def list_passages(
    conn: Db, user: Reader, lang: Lang | None = None, deck_id: str | None = None,
    scope: PassageScope = "all", source_kind: ReadingSourceKind | None = None,
    limit: PageLimit = 30, offset: PageOffset = 0,
    video_only: bool = False,
) -> ReadingPassagePage:
    filters = {"all": PASSAGE_VISIBILITY, "mine": "user_id = ?", "public": "is_public = 1", "studied": PASSAGE_VISIBILITY}[scope]
    params: list[str | int] = [] if scope == "public" else [user.id]
    if scope == "studied":
        filters += """ AND EXISTS (SELECT 1 FROM reading_quiz_attempts a WHERE a.user_id = ?
                         AND a.passage_id = reading_passages.id AND a.revision = reading_passages.quiz_revision)"""
        params.append(user.id)
    if lang is not None:
        filters += " AND lang = ?"
        params.append(lang)
    if deck_id is not None:
        filters += " AND deck_id = ?"
        params.append(deck_id)
    if video_only:
        filters += " AND episode_window_json IS NOT NULL AND source_kind = 'curated'"
    if source_kind is not None:
        filters += " AND source_kind = ?"
        params.append(source_kind)
    conn.execute("BEGIN")
    total = conn.execute(f"SELECT count(*) FROM reading_passages WHERE {filters}", params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT {SUMMARY_FIELDS}, episode_window_json IS NOT NULL AS has_episode, json_array_length(questions_json) AS question_count
            FROM reading_passages WHERE {filters} ORDER BY id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    ).fetchall()
    attempts = _attempts(conn, user.id, [row["id"] for row in rows])
    items = []
    for row in rows:
        record = dict(row)
        record["target_words"] = json.loads(record.pop("target_words_json"))
        record["target_word_count"] = len(record["target_words"])
        _private_progress(record, attempts.get(row["id"]))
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
    return _detail(conn, _visible_passage(conn, passage_id, user.id), user.id)


def _editable_passage(conn: sqlite3.Connection, passage_id: int, user: User) -> sqlite3.Row:
    if user.can_admin:
        row = conn.execute("SELECT * FROM reading_passages WHERE id = ?", (passage_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Passage not found")
        return row
    row = _visible_passage(conn, passage_id, user.id)
    if row["user_id"] != user.id:
        raise HTTPException(403, "Permission denied")
    return row


def _save_questions(
    conn: sqlite3.Connection, passage_id: int, user: User, questions: list[ReadingQuestion],
) -> ReadingPassageDetail:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _editable_passage(conn, passage_id, user)
        row = conn.execute(
            """UPDATE reading_passages SET questions_json = ?, last_answers_json = NULL, last_score = NULL,
                   last_total = NULL, updated_at = ? WHERE id = ? RETURNING *""",
            (json.dumps([question.model_dump() for question in questions], ensure_ascii=False), utc_timestamp(), passage_id),
        ).fetchone()
        return _detail(conn, row, user.id)


@router.post("/{passage_id}/questions", dependencies=[Depends(require_permission("ai.story"))])
async def generate_questions(
    passage_id: PassageId, payload: ReadingGenerateQuestionsRequest, conn: Db, user: Reader,
) -> ReadingPassageDetail:
    row = await run_in_threadpool(_editable_passage, conn, passage_id, user)
    passage = _detail(conn, row, user.id)

    async def generate_and_save() -> ReadingPassageDetail:
        questions = await llm.generate_reading_questions_for_passage(passage, payload)
        return await run_in_threadpool(_save_questions, conn, passage_id, user, questions)

    return await _from_llm(conn, user, "reading", generate_and_save)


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
        if payload.expected_revision is not None and payload.expected_revision != row["quiz_revision"]:
            raise HTTPException(409, "本篇题目已经更新，请载入新版后再作答。")
        questions = [ReadingQuestion.model_validate(question) for question in json.loads(row["questions_json"])]
        report = _grade(passage_id, questions, payload.answers)
        now = utc_timestamp()
        answers = json.dumps(payload.answers, ensure_ascii=False)
        conn.execute("""INSERT INTO reading_quiz_attempts(user_id,passage_id,revision,answers_json,score,total,completed_at)
                     VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,passage_id,revision) DO UPDATE SET
                     answers_json=excluded.answers_json, score=excluded.score, total=excluded.total,
                     completed_at=excluded.completed_at""",
                     (user.id, passage_id, row["quiz_revision"], answers, report.score, report.total, now))
        if row["user_id"] == user.id:
            conn.execute(
                """UPDATE reading_passages SET last_answers_json = ?, last_score = ?, last_total = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (answers, report.score, report.total, now, passage_id, user.id),
            )
        return report


@router.patch("/{passage_id}")
def set_public(passage_id: PassageId, payload: ReadingPatchRequest, conn: Db, user: ReadingAdmin) -> ReadingPassageDetail:
    with conn:
        row = conn.execute("UPDATE reading_passages SET is_public = ?, updated_at = ? WHERE id = ? RETURNING *",
                           (int(payload.is_public), utc_timestamp(), passage_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Passage not found")
        return _detail(conn, row, user.id)


@router.delete("/{passage_id}", status_code=204)
def delete_passage(passage_id: PassageId, conn: Db, user: Reader) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not user.can_admin and _visible_passage(conn, passage_id, user.id)["user_id"] != user.id:
            raise HTTPException(403, "Permission denied")
        if conn.execute("DELETE FROM reading_passages WHERE id = ?", (passage_id,)).rowcount == 0:
            raise HTTPException(404, "Passage not found")
    return Response(status_code=204)
