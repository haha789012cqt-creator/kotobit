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
EXAMPLE_SELECT = """
SELECT e.*, m.audio_path, m.image_path, m.duration_ms, m.mime_audio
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


def save_deck(conn: sqlite3.Connection, deck: DeckCreate, category: str, *, upsert: bool = False) -> None:
    now = utc_timestamp()
    sql = """INSERT INTO decks(id, name, description, lang, category, cover_image, meta_json, created_at, updated_at)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"""
    if upsert:
        sql += """ ON CONFLICT(id) DO UPDATE SET name = excluded.name, description = excluded.description,
                   lang = excluded.lang, category = excluded.category, cover_image = excluded.cover_image,
                   meta_json = excluded.meta_json, updated_at = excluded.updated_at"""
    conn.execute(sql, (deck.id, deck.name, deck.description, deck.lang, category,
                       deck.cover_image, _json(deck.meta), now, now))


def deck_summary(row: sqlite3.Row) -> JsonObject:
    return _decode(row, "meta")


def upsert_word(conn: sqlite3.Connection, word: WordInput) -> int:
    fields = _word_fields(word)
    now = utc_timestamp()
    fields.update(created_at=now, updated_at=now)
    columns = ", ".join(fields)
    parameters = ", ".join(f":{column}" for column in fields)
    updates = ", ".join(f"{column} = excluded.{column}" for column in fields if column != "created_at")
    return conn.execute(
        f"INSERT INTO words ({columns}) VALUES ({parameters}) "
        f"ON CONFLICT(lang, text) DO UPDATE SET {updates} RETURNING id", fields,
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
    for kind in ("audio", "image"):
        path = result.pop(f"{kind}_path")
        result[f"{kind}_url"] = f"/media/{quote(path)}" if path else None
    return result


def word_details(conn: sqlite3.Connection, rows: Sequence[sqlite3.Row]) -> list[JsonObject]:
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    placeholders = ",".join("?" for _ in ids)
    examples: dict[int, list[JsonObject]] = defaultdict(list)
    for row in conn.execute(f"{EXAMPLE_SELECT} WHERE e.word_id IN ({placeholders}) ORDER BY e.id", ids):
        examples[row["word_id"]].append(example_detail(row))
    decks: dict[int, list[str]] = defaultdict(list)
    for row in conn.execute(f"SELECT * FROM deck_words WHERE word_id IN ({placeholders}) ORDER BY deck_id", ids):
        decks[row["word_id"]].append(row["deck_id"])
    states = {row["word_id"]: dict(row) for row in conn.execute(
        f"SELECT * FROM review_states WHERE word_id IN ({placeholders})", ids,
    )}
    return [dict(_decode(row, "tags"), examples=examples[row["id"]], deck_ids=decks[row["id"]],
                 review_state=states[row["id"]]) for row in rows]
