import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from ..catalog import (
    EXAMPLE_SELECT, JsonObject, attach_word, example_detail, update_word, upsert_example,
    upsert_word, word_details,
)
from ..db import CUSTOM_DECK_ID
from ..schemas import ExampleCreate, ExampleDetail, Lang, SourceType, WordCreate, WordDetail, WordPage, WordPatch
from . import Db, PageLimit, PageOffset, WordId

router = APIRouter(tags=["words"])
SearchQuery = Annotated[str, Query(min_length=1, max_length=200, pattern=r"^[^\x00]+$")]


def _word_or_404(conn: sqlite3.Connection, word_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Word not found")
    return row


@router.get("/words", response_model=WordPage)
def list_words(
    conn: Db, deck_id: str | None = None, lang: Lang | None = None,
    q: SearchQuery | None = None, source_type: SourceType | None = None,
    limit: PageLimit = 20, offset: PageOffset = 0,
) -> JsonObject:
    clauses, params = [], []
    tables, order = "words w", "w.id"
    if deck_id is not None:
        tables += " JOIN deck_words dw ON dw.word_id = w.id"
        clauses.append("dw.deck_id = ?")
        params.append(deck_id)
        order = "dw.sort_order, w.id"
    if lang:
        clauses.append("w.lang = ?")
        params.append(lang)
    if q and q.strip():
        clauses.append("(instr(lower(w.text), ?) OR instr(lower(w.reading), ?) OR instr(lower(w.meaning_zh), ?) "
                       "OR instr(lower(w.meaning_en), ?))")
        params.extend([q.strip().lower()] * 4)
    if source_type:
        clauses.append("EXISTS (SELECT 1 FROM examples e WHERE e.word_id = w.id AND e.source_type = ?)")
        params.append(source_type)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    conn.execute("BEGIN")
    total = conn.execute(f"SELECT count(*) FROM {tables}{where}", params).fetchone()[0]
    rows = conn.execute(f"SELECT w.* FROM {tables}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                        (*params, limit, offset)).fetchall()
    return {"items": word_details(conn, rows), "total": total, "limit": limit, "offset": offset}


@router.get("/words/{word_id}", response_model=WordDetail)
def get_word(word_id: WordId, conn: Db) -> JsonObject:
    conn.execute("BEGIN")
    return word_details(conn, [_word_or_404(conn, word_id)])[0]


@router.post("/words", response_model=WordDetail, status_code=201)
def create_word(payload: WordCreate, conn: Db) -> JsonObject:
    deck_id = payload.deck_id or CUSTOM_DECK_ID
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM decks WHERE id = ?", (deck_id,)).fetchone():
            raise HTTPException(404, "Deck not found")
        word_id = upsert_word(conn, payload)
        attach_word(conn, deck_id, word_id)
        if payload.example:
            upsert_example(conn, word_id, payload.lang, payload.example)
        return word_details(conn, [_word_or_404(conn, word_id)])[0]


@router.patch("/words/{word_id}", response_model=WordDetail)
def patch_word(word_id: WordId, payload: WordPatch, conn: Db) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _word_or_404(conn, word_id)
        try:
            update_word(conn, word_id, payload)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "A word with that language and headword already exists") from exc
        return word_details(conn, [_word_or_404(conn, word_id)])[0]


@router.delete("/words/{word_id}", status_code=204)
def delete_word(word_id: WordId, conn: Db) -> Response:
    with conn:
        if not conn.execute("DELETE FROM words WHERE id = ?", (word_id,)).rowcount:
            raise HTTPException(404, "Word not found")
    return Response(status_code=204)


@router.post("/words/{word_id}/examples", response_model=ExampleDetail, status_code=201)
def add_example(word_id: WordId, payload: ExampleCreate, conn: Db) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        word = _word_or_404(conn, word_id)
        example_id = upsert_example(conn, word_id, word["lang"], payload)
        return example_detail(conn.execute(f"{EXAMPLE_SELECT} WHERE e.id = ?", (example_id,)).fetchone())


@router.get("/examples/search", response_model=list[ExampleDetail])
def search_examples(
    conn: Db, q: SearchQuery, lang: Lang | None = None, source_type: SourceType | None = None,
    limit: PageLimit = 20, offset: PageOffset = 0,
) -> list[JsonObject]:
    query = q.strip()
    if not query:
        return []
    sql = EXAMPLE_SELECT
    if len(query) >= 3:
        sql += " JOIN examples_fts ON examples_fts.rowid = e.id WHERE examples_fts MATCH ?"
        params = ['"' + query.replace('"', '""') + '"']
        order = "examples_fts.rank, e.id"
    else:
        sql += " WHERE (instr(lower(e.sentence), ?) OR instr(lower(e.translation_zh), ?) OR instr(lower(e.source_title), ?))"
        params = [query.lower()] * 3
        order = "e.id"
    if lang:
        sql += " AND e.lang = ?"
        params.append(lang)
    if source_type:
        sql += " AND e.source_type = ?"
        params.append(source_type)
    rows = conn.execute(f"{sql} ORDER BY {order} LIMIT ? OFFSET ?", (*params, limit, offset))
    return [example_detail(row) for row in rows]
