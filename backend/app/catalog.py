"""SQLite catalog writes shared by the API and content pack importer."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from .db import utc_timestamp
from .schemas import DeckCreate, ExampleCreate, WordInput, WordPatch

JsonObject = dict[str, Any]
VISIBLE_WORD = "(w.owner_user_id IS NULL OR w.owner_user_id = ?)"
VISIBLE_DECK = "(d.owner_user_id IS NULL OR d.owner_user_id = ?)"
EXAMPLE_SELECT = """
SELECT e.*, m.audio_path, m.image_path, m.video_path, m.duration_ms, m.mime_audio
FROM examples AS e LEFT JOIN media_assets AS m ON m.id = e.media_id
"""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _decode(row: sqlite3.Row, *columns: str) -> JsonObject:
    result = dict(row)
    for column in columns:
        result[column] = json.loads(result.pop(f"{column}_json"))
    return result


def _word_fields(word: WordPatch) -> JsonObject:
    fields = word.model_dump(exclude_unset=True, include=set(WordPatch.model_fields))
    if "tags" in fields:
        fields["tags_json"] = _json(fields.pop("tags"))
    return fields


class DeckConflict(ValueError):
    pass


def save_deck(
    conn: sqlite3.Connection, deck: DeckCreate, category: str, *,
    owner_user_id: int | None = None, upsert: bool = False,
) -> None:
    now = utc_timestamp()
    sql = """INSERT INTO decks(id, name, description, lang, category, cover_image, meta_json, created_at, updated_at,
                              owner_user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
    if upsert:
        sql += """ ON CONFLICT(id) DO UPDATE SET name = excluded.name, description = excluded.description,
                   lang = excluded.lang, category = excluded.category, cover_image = excluded.cover_image,
                   meta_json = excluded.meta_json, updated_at = excluded.updated_at
                   WHERE decks.owner_user_id IS excluded.owner_user_id"""
    else:
        sql += " ON CONFLICT(id) DO NOTHING"
    result = conn.execute(sql, (deck.id, deck.name, deck.description, deck.lang, category,
                                deck.cover_image, _json(deck.meta), now, now, owner_user_id))
    if not result.rowcount:
        raise DeckConflict("Deck ID already exists")


def deck_summary(row: sqlite3.Row) -> JsonObject:
    details = _decode(row, "meta")
    return dict(details, is_public=details["owner_user_id"] is None)


def upsert_word(
    conn: sqlite3.Connection, word: WordInput, *, owner_user_id: int | None = None, keep_existing_words: bool = False,
) -> int:
    if keep_existing_words and owner_user_id is None:
        existing = conn.execute(
            "SELECT id FROM words WHERE owner_user_id IS NULL AND lang = ? AND text = ?", (word.lang, word.text),
        ).fetchone()
        if existing is not None:
            return existing["id"]
    fields = _word_fields(word)
    now = utc_timestamp()
    fields.update(created_at=now, updated_at=now, owner_user_id=owner_user_id)
    columns = ", ".join(fields)
    parameters = ", ".join(f":{column}" for column in fields)
    updates = ", ".join(f"{column} = excluded.{column}" for column in fields if column not in {"created_at", "owner_user_id"})
    conflict = "(lang, text) WHERE owner_user_id IS NULL" if owner_user_id is None else (
        "(owner_user_id, lang, text) WHERE owner_user_id IS NOT NULL"
    )
    return conn.execute(
        f"INSERT INTO words ({columns}) VALUES ({parameters}) "
        f"ON CONFLICT {conflict} DO UPDATE SET {updates} RETURNING id", fields,
    ).fetchone()[0]


def update_word(conn: sqlite3.Connection, word_id: int, patch: WordPatch) -> None:
    fields = _word_fields(patch)
    if not fields:
        return
    fields.update(updated_at=utc_timestamp())
    updates = ", ".join(f"{column} = :{column}" for column in fields)
    conn.execute(f"UPDATE words SET {updates} WHERE id = :word_id", dict(fields, word_id=word_id))
    if "lang" in fields:
        conn.execute("UPDATE examples SET lang = ? WHERE word_id = ?", (fields["lang"], word_id))


def attach_word(conn: sqlite3.Connection, deck_id: str, word_id: int, sort_order: int | None = None) -> None:
    if sort_order is None:
        conn.execute(
            """INSERT INTO deck_words(deck_id, word_id, sort_order)
               SELECT ?, ?, coalesce(max(sort_order) + 1, 0) FROM deck_words WHERE deck_id = ?
               ON CONFLICT(deck_id, word_id) DO NOTHING""",
            (deck_id, word_id, deck_id),
        )
    else:
        conn.execute(
            """INSERT INTO deck_words(deck_id, word_id, sort_order) VALUES (?, ?, ?)
               ON CONFLICT(deck_id, word_id) DO UPDATE SET sort_order = excluded.sort_order""",
            (deck_id, word_id, sort_order),
        )


def upsert_example(
    conn: sqlite3.Connection, word_id: int, lang: str, example: ExampleCreate, media_id: str | None = None,
) -> int:
    if example.external_key:
        match = conn.execute(
            "SELECT id FROM examples WHERE word_id = ? AND external_key = ?", (word_id, example.external_key),
        ).fetchone()
    else:
        match = conn.execute(
            "SELECT id FROM examples WHERE word_id = ? AND sentence = ? ORDER BY id LIMIT 1",
            (word_id, example.sentence),
        ).fetchone()
    values = (lang, example.source_type, example.sentence, example.reading_sentence,
              example.translation_zh, example.source_title, _json(example.source_meta), media_id)
    if match:
        conn.execute(
            """UPDATE examples SET lang = ?, source_type = ?, sentence = ?, reading_sentence = ?,
               translation_zh = ?, source_title = ?, source_meta_json = ?, media_id = coalesce(?, media_id)
               WHERE id = ?""", (*values, match["id"]),
        )
        return match["id"]
    return conn.execute(
        """INSERT INTO examples(lang, source_type, sentence, reading_sentence, translation_zh, source_title,
           source_meta_json, media_id, word_id, external_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           RETURNING id""", (*values, word_id, example.external_key, utc_timestamp()),
    ).fetchone()[0]


def example_detail(row: sqlite3.Row) -> JsonObject:
    result = _decode(row, "source_meta")
    for kind in ("audio", "image", "video"):
        path = result.pop(f"{kind}_path")
        result[f"{kind}_url"] = f"/media/{quote(path)}" if path else None
    return result


def visible_word(conn: sqlite3.Connection, word_id: int, user_id: int) -> sqlite3.Row | None:
    return conn.execute(f"SELECT w.* FROM words w WHERE w.id = ? AND {VISIBLE_WORD}", (word_id, user_id)).fetchone()


def new_review_state(created_at: str) -> JsonObject:
    return dict(state=0, stability=0.0, difficulty=0.0, reps=0, lapses=0, last_review_at=None, due_at=created_at)


def review_states_for(conn: sqlite3.Connection, word_ids: Sequence[int], user_id: int) -> dict[int, JsonObject]:
    if not word_ids:
        return {}
    placeholders = ",".join("?" for _ in word_ids)
    return {row["id"]: dict(row) if row["state"] is not None else new_review_state(row["created_at"])
            for row in conn.execute(
                f"""SELECT w.id, w.created_at, r.* FROM words w LEFT JOIN user_review_states r
                    ON r.word_id = w.id AND r.user_id = ? WHERE w.id IN ({placeholders})""", (user_id, *word_ids),
            )}


def word_details(conn: sqlite3.Connection, rows: Sequence[sqlite3.Row], user_id: int) -> list[JsonObject]:
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    placeholders = ",".join("?" for _ in ids)
    examples: dict[int, list[JsonObject]] = defaultdict(list)
    for row in conn.execute(f"{EXAMPLE_SELECT} WHERE e.word_id IN ({placeholders}) ORDER BY e.id", ids):
        examples[row["word_id"]].append(example_detail(row))
    decks: dict[int, list[str]] = defaultdict(list)
    for row in conn.execute(
        f"""SELECT dw.word_id, dw.deck_id FROM deck_words dw JOIN decks d ON d.id = dw.deck_id
            WHERE dw.word_id IN ({placeholders}) AND {VISIBLE_DECK} ORDER BY dw.deck_id""", (*ids, user_id),
    ):
        decks[row["word_id"]].append(row["deck_id"])
    states = review_states_for(conn, ids, user_id)
    words = []
    for row in rows:
        word = _decode(row, "tags")
        word_id = row["id"]
        credit = word.pop("dictionary_credit_json", "")
        if credit:
            word["dictionary_credit"] = json.loads(credit)
        mnemonic = word.pop("mnemonic_json")
        words.append(dict(word, is_public=row["owner_user_id"] is None, examples=examples[word_id], deck_ids=decks[word_id], review_state=states[word_id],
                          mnemonic=json.loads(mnemonic) if mnemonic else None))
    return words
