"""Import curated Kotobit reading passages from JSON files."""

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, StringConstraints, TypeAdapter, model_validator

from .db import connect, init_db, utc_timestamp
from .schemas import Lang, ReadingContent, ReadingEpisodeWindow, ReadingLength, ReadingStyle, ReadingTargetWord

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TargetWordInput(BaseModel):
    text: NonEmptyText
    reading: str | None = None
    meaning_zh: str | None = None


class CuratedPassage(ReadingContent):
    slug: NonEmptyText
    lang: Lang
    deck_id: str | None = None
    deck_name: str | None = None
    style: ReadingStyle
    length: ReadingLength
    difficulty: str
    topic: str | None = None
    source_label: str
    target_words: list[NonEmptyText | TargetWordInput]
    episode_window: ReadingEpisodeWindow | None = None

    @model_validator(mode="after")
    def video_needs_deck(self) -> Self:
        if self.episode_window and not self.deck_id:
            raise ValueError("A video lesson must identify its source deck")
        return self


PASSAGES = TypeAdapter(list[CuratedPassage])


def _read_passages(path: Path) -> list[CuratedPassage]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        passages = payload.get("passages") if isinstance(payload, dict) else payload
        if not isinstance(passages, list):
            raise ValueError("Expected an array of passages or an object with a 'passages' array")
        return PASSAGES.validate_python(passages)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def _resolve_words(conn: sqlite3.Connection, passage: CuratedPassage) -> list[ReadingTargetWord]:
    words: dict[int, ReadingTargetWord] = {}
    for target in passage.target_words:
        text = target if isinstance(target, str) else target.text
        row = conn.execute(
            """SELECT id, text, reading, meaning_zh FROM words
               WHERE lang = ? AND owner_user_id IS NULL AND lower(text) = lower(?) LIMIT 1""",
            (passage.lang, text),
        ).fetchone()
        if row is not None:
            words[row["id"]] = ReadingTargetWord(
                word_id=row["id"], text=row["text"], reading=row["reading"] or "", meaning_zh=row["meaning_zh"],
            )
    return list(words.values())


def _upsert_passage(conn: sqlite3.Connection, admin_id: int, passage: CuratedPassage) -> int:
    words = _resolve_words(conn, passage)
    content = passage.model_dump(include={"segments", "questions"})
    now = utc_timestamp()
    conn.execute(
        """INSERT INTO reading_passages (
               slug, user_id, lang, deck_id, deck_name, style, length, difficulty, topic, title, title_zh,
               target_word_ids_json, target_words_json, segments_json, questions_json, source_label,
               episode_window_json, source_kind, is_public, created_at, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'curated', 1, ?, ?)
           ON CONFLICT(slug) WHERE slug <> '' DO UPDATE SET
               lang = excluded.lang, deck_id = excluded.deck_id, deck_name = excluded.deck_name,
               style = excluded.style, length = excluded.length, difficulty = excluded.difficulty,
               topic = excluded.topic, title = excluded.title, title_zh = excluded.title_zh,
               target_word_ids_json = excluded.target_word_ids_json, target_words_json = excluded.target_words_json,
               segments_json = excluded.segments_json, questions_json = excluded.questions_json,
               source_kind = excluded.source_kind, source_label = excluded.source_label,
               episode_window_json = excluded.episode_window_json,
               is_public = excluded.is_public, updated_at = excluded.updated_at""",
        (passage.slug, admin_id, passage.lang, passage.deck_id or "", passage.deck_name or "", passage.style,
         passage.length, passage.difficulty, passage.topic or "", passage.title, passage.title_zh,
         json.dumps([word.word_id for word in words]), json.dumps([word.model_dump() for word in words], ensure_ascii=False),
         json.dumps(content["segments"], ensure_ascii=False), json.dumps(content["questions"], ensure_ascii=False),
         passage.source_label, passage.episode_window.model_dump_json() if passage.episode_window else None, now, now),
    )
    return len(words)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import curated reading passages as public passages.")
    parser.add_argument("files", metavar="PASSAGES.json", type=Path, nargs="+")
    args = parser.parse_args(argv)

    try:
        init_db()
        passages = [passage for path in args.files for passage in _read_passages(path)]
        with connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owner = conn.execute("SELECT id FROM users ORDER BY (role_id = 'admin') DESC, id LIMIT 1").fetchone()
            if owner is None:
                raise ValueError("No users exist in the database. Start the app and create a user before importing.")
            word_counts = [_upsert_passage(conn, owner["id"], passage) for passage in passages]
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    for passage, count in zip(passages, word_counts):
        print(f"{passage.slug}: {passage.title} ({count} linked words)")
    print(f"Imported {len(passages)} curated passage(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
