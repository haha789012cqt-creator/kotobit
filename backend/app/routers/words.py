import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..auth import User, require_permission
from ..catalog import (
    EXAMPLE_SELECT, VISIBLE_DECK, VISIBLE_WORD, JsonObject, attach_word, example_detail, review_states_for,
    update_word, upsert_example, upsert_word, visible_word, word_details,
)
from ..schemas import ExampleCreate, ExampleDetail, ExampleSearchHit, Lang, SourceType, WordCreate, WordDetail, WordPage, WordPatch
from . import Db, PageLimit, PageOffset, WordId

router = APIRouter(tags=["words"])
SearchQuery = Annotated[str, Query(min_length=1, max_length=200, pattern=r"^[^\x00]+$")]
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
Writer = Annotated[User, Depends(require_permission("vocab.write"))]


def _word_or_404(conn: sqlite3.Connection, word_id: int, user: User, *, write: bool = False) -> sqlite3.Row:
    if write and user.can_admin:
        row = conn.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    else:
        row = visible_word(conn, word_id, user.id)
    if row is None:
        raise HTTPException(404, "Word not found")
    if write and not user.can_admin and row["owner_user_id"] != user.id:
        raise HTTPException(403, "Permission denied")
    return row


@router.get("/words", response_model=WordPage)
def list_words(
    conn: Db, user: Reader, deck_id: str | None = None, lang: Lang | None = None,
    q: SearchQuery | None = None, source_type: SourceType | None = None,
    limit: PageLimit = 20, offset: PageOffset = 0,
) -> JsonObject:
    clauses, params = [VISIBLE_WORD], [user.id]
    tables, order = "words w", "w.id"
    if deck_id is not None:
        tables += " JOIN deck_words dw ON dw.word_id = w.id JOIN decks d ON d.id = dw.deck_id"
        clauses.extend(("dw.deck_id = ?", VISIBLE_DECK))
        params.extend((deck_id, user.id))
        order = "dw.sort_order, w.id"
    if lang:
        clauses.append("w.lang = ?")
        params.append(lang)
    query = q.strip() if q else ""
    if len(query) >= 3:
        clauses.append("w.id IN (SELECT rowid FROM words_fts WHERE words_fts MATCH ?)")
        params.append('"' + query.replace('"', '""') + '"')
    elif query:
        clauses.append("(instr(lower(w.text), ?) OR instr(lower(w.reading), ?) OR instr(lower(w.meaning_zh), ?) "
                       "OR instr(lower(w.meaning_en), ?))")
        params.extend([query.lower()] * 4)
    if source_type:
        clauses.append("EXISTS (SELECT 1 FROM examples e WHERE e.word_id = w.id AND e.source_type = ?)")
        params.append(source_type)
    where = " WHERE " + " AND ".join(clauses)
    conn.execute("BEGIN")
    total = conn.execute(f"SELECT count(*) FROM {tables}{where}", params).fetchone()[0]
    rows = conn.execute(f"SELECT w.* FROM {tables}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                        (*params, limit, offset)).fetchall()
    return {"items": word_details(conn, rows, user.id), "total": total, "limit": limit, "offset": offset}


@router.get("/words/{word_id}", response_model=WordDetail)
def get_word(word_id: WordId, conn: Db, user: Reader) -> JsonObject:
    conn.execute("BEGIN")
    return word_details(conn, [_word_or_404(conn, word_id, user)], user.id)[0]


@router.post("/words", response_model=WordDetail, status_code=201)
def create_word(payload: WordCreate, conn: Db, user: Writer) -> JsonObject:
    deck_id = payload.deck_id or user.personal_deck_id
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        deck = conn.execute(f"SELECT owner_user_id FROM decks d WHERE id = ? AND {VISIBLE_DECK}",
                            (deck_id, user.id)).fetchone()
        if deck is None:
            raise HTTPException(404, "Deck not found")
        if deck["owner_user_id"] is None and not user.can_admin:
            raise HTTPException(403, "Permission denied")
        word_id = upsert_word(conn, payload, owner_user_id=user.id)
        attach_word(conn, deck_id, word_id)
        if payload.example:
            upsert_example(conn, word_id, payload.lang, payload.example)
        return word_details(conn, [_word_or_404(conn, word_id, user)], user.id)[0]


@router.patch("/words/{word_id}", response_model=WordDetail)
def patch_word(word_id: WordId, payload: WordPatch, conn: Db, user: Writer) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _word_or_404(conn, word_id, user, write=True)
        try:
            update_word(conn, word_id, payload)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "A word with that language and headword already exists") from exc
        return word_details(conn, [_word_or_404(conn, word_id, user, write=True)], user.id)[0]


@router.delete("/words/{word_id}", status_code=204)
def delete_word(word_id: WordId, conn: Db, user: Writer) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _word_or_404(conn, word_id, user, write=True)
        conn.execute("DELETE FROM words WHERE id = ?", (word_id,))
    return Response(status_code=204)


@router.post("/words/{word_id}/examples", response_model=ExampleDetail, status_code=201)
def add_example(word_id: WordId, payload: ExampleCreate, conn: Db, user: Writer) -> JsonObject:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        word = _word_or_404(conn, word_id, user, write=True)
        example_id = upsert_example(conn, word_id, word["lang"], payload)
        return example_detail(conn.execute(f"{EXAMPLE_SELECT} WHERE e.id = ?", (example_id,)).fetchone())


@router.get("/examples/search", response_model=list[ExampleSearchHit])
def search_examples(
    conn: Db, user: Reader, q: SearchQuery, lang: Lang | None = None, source_type: SourceType | None = None,
    limit: PageLimit = 20, offset: PageOffset = 0,
) -> list[JsonObject]:
    query = q.strip()
    if not query:
        return []
    sql = EXAMPLE_SELECT + " JOIN words w ON w.id = e.word_id"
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
    conn.execute("BEGIN")
    rows = conn.execute(f"{sql} AND {VISIBLE_WORD} ORDER BY {order} LIMIT ? OFFSET ?",
                        (*params, user.id, limit, offset)).fetchall()
    states = review_states_for(conn, list({row["word_id"] for row in rows}), user.id)
    return [dict(example_detail(row), review_state=states[row["word_id"]]) for row in rows]
