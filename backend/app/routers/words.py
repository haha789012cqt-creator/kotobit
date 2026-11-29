import re
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .. import nlp
from ..auth import User, require_permission
from ..catalog import (
    EXAMPLE_SELECT, VISIBLE_DECK, VISIBLE_WORD, JsonObject, attach_word, example_detail, review_states_for,
    update_word, upsert_example, upsert_word, visible_word, word_details,
)
from ..db import ensure_personal_deck
from ..fsrs import MASTERED_STABILITY_DAYS, NEW, REVIEW
from ..schemas import (
    ExampleCreate, ExampleDetail, ExampleSearchHit, Lang, MasteryBatchRequest, MasteryBatchResponse, MasteryStatus,
    SourceType, WordCreate, WordDetail, WordLookupResult, WordPage, WordPatch, WordSaveResult, WordSummary,
)
from . import Db, PageLimit, PageOffset, WordId

router = APIRouter(tags=["words"])
SearchQuery = Annotated[str, Query(min_length=1, max_length=200, pattern=r"^[^\x00]+$")]
LookupQuery = Annotated[str, Query(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
Writer = Annotated[User, Depends(require_permission("vocab.write"))]
SUMMARY_COLUMNS = "w.id, w.lang, w.text, coalesce(w.reading, '') AS reading, " \
                  "coalesce(w.pitch_or_pos, '') AS pitch_or_pos, w.meaning_zh"
KANJI = re.compile(r"[\u4e00-\u9fff]")
FAMILY_SUFFIXES = (
    "ation", "ition", "ment", "ness", "able", "ible", "ical", "less", "ity", "ous", "ive", "ful", "ing",
    "ed", "ly", "er", "or", "al", "es", "s",
)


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


def _exact_lookup(
    conn: sqlite3.Connection, user_id: int, lang: Lang, query: str, *, match_reading: bool = False,
) -> sqlite3.Row | None:
    match = "lower(w.text) = lower(?)"
    if match_reading:
        return conn.execute(
            f"""SELECT w.* FROM words w WHERE w.lang = ? AND {VISIBLE_WORD} AND ({match} OR w.reading = ?)
                ORDER BY ({match}) DESC, w.id LIMIT 1""", (lang, user_id, query, query, query),
        ).fetchone()
    return conn.execute(f"SELECT w.* FROM words w WHERE w.lang = ? AND {VISIBLE_WORD} AND {match} ORDER BY w.id LIMIT 1",
                        (lang, user_id, query)).fetchone()


def _lookup_candidates(conn: sqlite3.Connection, user_id: int, lang: Lang, query: str) -> list[JsonObject]:
    if len(query) >= 3:
        match = "w.id IN (SELECT rowid FROM words_fts WHERE words_fts MATCH ?)"
        params = ('"' + query.replace('"', '""') + '"',)
    else:
        match = "(" + " OR ".join(
            f"instr(lower(w.{field}), lower(?)) > 0" for field in ("text", "reading", "meaning_zh", "meaning_en")
        ) + ")"
        params = (query,) * 4
    return [dict(row) for row in conn.execute(
        f"""SELECT {SUMMARY_COLUMNS} FROM words w WHERE w.lang = ? AND {VISIBLE_WORD} AND {match}
            ORDER BY (instr(lower(w.text), lower(?)) = 1 OR instr(lower(w.reading), lower(?)) = 1) DESC,
                     length(w.text), w.id LIMIT 5""", (lang, user_id, *params, query, query),
    )]


@router.get("/words/lookup", response_model=WordLookupResult)
def lookup_word(conn: Db, user: Reader, lang: Lang, q: LookupQuery, lemma: str | None = None) -> JsonObject:
    conn.execute("BEGIN")
    query = q.strip()
    word = _exact_lookup(conn, user.id, lang, query, match_reading=True) if query else None
    if word is None and lemma and (given_lemma := lemma.strip()):
        word = _exact_lookup(conn, user.id, lang, given_lemma)
    if word is None and lang == "ja" and query:
        token = next((token for token in nlp.analyze_text(query, "ja") if token["is_word"]), None)
        if token and token["lemma"] and token["lemma"] != query:
            word = _exact_lookup(conn, user.id, lang, token["lemma"])
    if word is None:
        candidates = _lookup_candidates(conn, user.id, lang, query) if query else []
        return dict(found=False, word=None, in_saved_deck=False, candidates=candidates)
    details = word_details(conn, [word], user.id)[0]
    return dict(found=True, word=details, in_saved_deck=user.personal_deck_id in details["deck_ids"], candidates=[])


@router.post("/words/mastery-batch")
def mastery_batch(payload: MasteryBatchRequest, conn: Db, user: Reader) -> MasteryBatchResponse:
    if not payload.terms:
        return MasteryBatchResponse(statuses={}, word_ids={})
    normalize = str.lower if payload.lang == "en" else str
    keys = tuple(dict.fromkeys(map(normalize, payload.terms)))
    key_column = "w.text"
    if payload.lang == "en":
        key_column = "lower(w.text)"
        if any(not term.isascii() for term in payload.terms):
            conn.create_function("unicode_lower", 1, str.lower, deterministic=True)
            key_column = "unicode_lower(w.text)"
    placeholders = ",".join("?" for _ in keys)
    matches: dict[str, tuple[int, MasteryStatus]] = {}
    for row in conn.execute(
        f"""SELECT w.id, {key_column} AS term, r.state, r.stability FROM words w
            LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?
            WHERE w.lang = ? AND {VISIBLE_WORD} AND {key_column} IN ({placeholders}) ORDER BY w.id""",
        (user.id, payload.lang, user.id, *keys),
    ):
        state = row["state"] or NEW
        status: MasteryStatus = "mastered" if state == REVIEW and row["stability"] >= MASTERED_STABILITY_DAYS else (
            "learning" if state > NEW else "new"
        )
        matches.setdefault(row["term"], (row["id"], status))
    statuses: dict[str, MasteryStatus] = {}
    word_ids: dict[str, int] = {}
    for term in payload.terms:
        key = normalize(term)
        if key in matches:
            word_ids[key], statuses[key] = matches[key]
            word_ids[term], statuses[term] = matches[key]
    return MasteryBatchResponse(statuses=statuses, word_ids=word_ids)


def _set_word_saved(conn: sqlite3.Connection, word_id: int, user: User, saved: bool) -> WordSaveResult:
    deck_id = user.personal_deck_id
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _word_or_404(conn, word_id, user)
        ensure_personal_deck(conn, user.id)
        if saved:
            attach_word(conn, deck_id, word_id)
        else:
            conn.execute("DELETE FROM deck_words WHERE deck_id = ? AND word_id = ?", (deck_id, word_id))
    return WordSaveResult(word_id=word_id, saved=saved, deck_id=deck_id)


@router.post("/words/{word_id}/save")
def save_word(word_id: WordId, conn: Db, user: Reader) -> WordSaveResult:
    return _set_word_saved(conn, word_id, user, True)


@router.delete("/words/{word_id}/save")
def unsave_word(word_id: WordId, conn: Db, user: Reader) -> WordSaveResult:
    return _set_word_saved(conn, word_id, user, False)


def _english_family_stem(text: str) -> str:
    text = text.lower()
    if not re.fullmatch(r"[a-z]{4,}", text):
        return ""
    return next((text[:-len(suffix)] for suffix in FAMILY_SUFFIXES
                 if text.endswith(suffix) and len(text) - len(suffix) >= 4), text)


@router.get("/words/{word_id}/related", response_model=list[WordSummary])
def related_words(
    word_id: WordId, conn: Db, user: Reader, limit: Annotated[int, Query(ge=1, le=24)] = 12,
) -> list[JsonObject]:
    conn.execute("BEGIN")
    word = _word_or_404(conn, word_id, user)
    scope = f"w.lang = ? AND w.id <> ? AND {VISIBLE_WORD}"
    if word["lang"] == "ja":
        kanji = tuple(dict.fromkeys(KANJI.findall(word["text"])))
        if not kanji:
            return []
        score = " + ".join("(instr(w.text, ?) > 0)" for _ in kanji)
        rows = conn.execute(
            f"""SELECT * FROM (SELECT {SUMMARY_COLUMNS}, {score} AS shared FROM words w WHERE {scope})
                WHERE shared > 0 ORDER BY shared DESC, length(text), id LIMIT ?""",
            (*kanji, "ja", word_id, user.id, limit),
        )
    else:
        stem = _english_family_stem(word["text"])
        if not stem:
            return []
        rows = conn.execute(
            f"""SELECT {SUMMARY_COLUMNS} FROM words w WHERE {scope} AND lower(w.text) GLOB ?
                ORDER BY length(w.text), w.id LIMIT ?""", ("en", word_id, user.id, stem + "*", limit),
        )
    return [dict(row) for row in rows]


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
