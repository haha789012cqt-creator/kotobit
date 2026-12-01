"""Apply reviewed public content corrections in place. Default: the first example-only errata."""
import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .config import get_settings
from .schemas import Category, Lang, ShortText, Slug, SourceType

TEXT_FIELDS = ("sentence", "translation_zh")
TextField = Literal["sentence", "translation_zh"]
ERRATA_DIR = Path(__file__).with_name("errata")
PATCH = ERRATA_DIR / "anime-examples-20261201.json"
ROUND_TWO = ERRATA_DIR / "anime-content-20261201-round2.json"
ROUND_THREE = ERRATA_DIR / "english-jlpt-20261201-round3.json"
WordField = Literal["reading", "meaning_zh", "pitch_or_pos"]


def _validate_changed_text(before: BaseModel, changes: dict, reasons: dict) -> None:
    if reasons.keys() != changes.keys():
        raise ValueError("Every corrected field needs its reason")
    if any(not value.strip() or value == getattr(before, field) for field, value in changes.items()):
        raise ValueError("Every replacement must contain changed text")


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentence: str
    translation_zh: str


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deck_id: Slug
    word_number: int = Field(gt=0)
    word: ShortText
    lang: Lang = "ja"
    category: Category = "anime"


class ExampleAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: SourceType = "anime"
    source_title: str = Field(min_length=1)
    source_meta: dict[str, JsonValue]
    external_key: str
    before: Pair


class Correction(Target, ExampleAnchor):
    changes: dict[TextField, str] = Field(min_length=1)
    reason: dict[TextField, str]

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        _validate_changed_text(self.before, self.changes, self.reason)
        return self


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["kotobit-example-errata-v1"] = Field(alias="schema")
    rows: list[Correction] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_rows(self) -> Self:
        keys = {(r.deck_id, r.word, r.source_title, r.external_key, r.before.sentence) for r in self.rows}
        if len(keys) != len(self.rows):
            raise ValueError("Duplicate correction in manifest")
        return self


class WordBefore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reading: str
    meaning_zh: str
    pitch_or_pos: str
    meaning_en: str
    register_tag: str
    notes: str
    tags: list[str]


class WordCorrection(Target):
    before: WordBefore
    alternate_sources: dict[Slug, WordBefore] = Field(default_factory=dict)
    changes: dict[WordField, str] = Field(min_length=1)
    reason: dict[WordField, str]

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        _validate_changed_text(self.before, self.changes, self.reason)
        if self.deck_id in self.alternate_sources:
            raise ValueError("Primary deck cannot also be an alternate source")
        for source in self.alternate_sources.values():
            if any(getattr(source, field) != getattr(self.before, field) for field in self.changes):
                raise ValueError("Alternate deck has a different pre-correction value")
        return self


class ContentManifest(Manifest):
    version: Literal["kotobit-content-errata-v2"] = Field(alias="schema")
    word_rows: list[WordCorrection] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_public_words(self) -> Self:
        if len({(row.lang, row.word) for row in self.word_rows}) != len(self.word_rows):
            raise ValueError("Duplicate public word correction")
        return self


class RenameExample(ExampleAnchor):
    sentence_after: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def changed_sentence(self) -> Self:
        if self.sentence_after is not None and (
            not self.sentence_after.strip() or self.sentence_after == self.before.sentence
        ):
            raise ValueError("Expected a changed example sentence")
        return self


class Rename(Target):
    new_word: ShortText
    before: WordBefore
    example: RenameExample
    reason: str = Field(min_length=1)


class MultilingualManifest(ContentManifest):
    version: Literal["kotobit-content-errata-v3"] = Field(alias="schema")
    renames: list[Rename]

    @model_validator(mode="after")
    def non_overlapping_names(self) -> Self:
        used = {(r.lang, r.word.casefold()) for r in [*self.word_rows, *self.rows]}
        for row in self.renames:
            names = {(row.lang, spelling.casefold()) for spelling in (row.word, row.new_word)}
            if row.word == row.new_word or used & names:
                raise ValueError("Conflicting headword corrections in manifest")
            used.update(names)
        return self


def _word_candidates(
    conn: sqlite3.Connection, target: Target, deck_ids: tuple[str, ...], spellings: tuple[str, ...],
) -> list[sqlite3.Row]:
    decks = ", ".join("?" for _ in deck_ids)
    texts = ", ".join("?" for _ in spellings)
    return conn.execute(f"""
        SELECT d.id AS deck_id, w.id, w.text, w.reading, w.meaning_zh, w.pitch_or_pos, w.meaning_en,
               w.register_tag, w.notes, w.tags_json
        FROM decks d JOIN deck_words dw ON dw.deck_id = d.id JOIN words w ON w.id = dw.word_id
        WHERE d.id IN ({decks}) AND d.owner_user_id IS NULL AND d.category = ? AND d.lang = ?
          AND w.owner_user_id IS NULL AND w.lang = ? AND w.text IN ({texts})
        """, (*deck_ids, target.category, target.lang, target.lang, *spellings)).fetchall()


def _word_metadata(row: sqlite3.Row) -> dict | None:
    fields = {key: row[key] for key in WordBefore.model_fields if key != "tags"}
    try:
        fields["tags"] = json.loads(row["tags_json"])
    except (TypeError, ValueError):
        return None
    return fields


def correct_word(conn: sqlite3.Connection, patch: WordCorrection, apply: bool) -> dict:
    result = {"target": "word", "deck_id": patch.deck_id, "word": patch.word, "status": "skipped"}
    origins = {patch.deck_id: patch.before, **patch.alternate_sources}
    candidates = _word_candidates(conn, patch, tuple(origins), (patch.word,))
    if not candidates or len({row["id"] for row in candidates}) != 1:
        return {**result, "reason": "ambiguous" if candidates else "not_found"}
    row = candidates[0]
    result["word_id"] = row["id"]
    current = _word_metadata(row)
    # An imported public word can carry the reviewed snapshot of either source deck, depending
    # on install order. Require membership in the exact deck corresponding to a matching snapshot.
    snapshots = [origins[r["deck_id"]].model_dump() for r in candidates]
    if any(current == (before | patch.changes) for before in snapshots):
        return {**result, "status": "already"}
    if current not in snapshots:
        return {**result, "reason": "mismatch"}
    if apply:
        assignments = ", ".join(f"{field} = ?" for field in patch.changes)
        updated = conn.execute(f"""UPDATE words SET {assignments}
            WHERE id = ? AND owner_user_id IS NULL AND lang = ? AND text = ?
              AND reading = ? AND meaning_zh = ?""",
            (*patch.changes.values(), row["id"], patch.lang, patch.word, row["reading"], row["meaning_zh"]))
        if updated.rowcount != 1:
            raise sqlite3.IntegrityError("Word changed during correction")
    return {**result, "status": "updated" if apply else "would_update", "fields": list(patch.changes)}


def _unchanged_source(row: sqlite3.Row, patch: ExampleAnchor) -> bool:
    try:
        meta = json.loads(row["source_meta_json"] or "{}")
    except (TypeError, ValueError):
        return False
    return meta == patch.source_meta and not row["reading_sentence"] and row["media_id"] is None


def correct_rename(conn: sqlite3.Connection, patch: Rename, apply: bool) -> dict:
    result = {"target": "rename", "deck_id": patch.deck_id, "word": patch.word,
              "new_word": patch.new_word, "status": "skipped"}
    candidates = _word_candidates(conn, patch, (patch.deck_id,), (patch.word, patch.new_word))
    if len(candidates) != 1:
        return {**result, "reason": "name_conflict" if candidates else "not_found"}
    word = candidates[0]
    word_id = word["id"]
    result["word_id"] = word_id
    # Lookups are case-insensitive. An existing destination, including a private copy,
    # is never selected or merged. A different public spelling of the old name is ambiguous.
    collision = conn.execute("""SELECT 1 FROM words WHERE lang=? AND id<>? AND
        (text=? COLLATE NOCASE OR (owner_user_id IS NULL AND text=? COLLATE NOCASE)) LIMIT 1""",
        (patch.lang, word_id, patch.new_word, patch.word)).fetchone()
    if collision:
        return {**result, "reason": "name_conflict"}
    shared = conn.execute("""SELECT 1 FROM deck_words dw JOIN decks d ON d.id=dw.deck_id
        WHERE dw.word_id=? AND d.owner_user_id IS NULL AND d.id<>? LIMIT 1""", (word_id, patch.deck_id)).fetchone()
    if shared:
        return {**result, "reason": "shared_public_word"}
    if _word_metadata(word) != patch.before.model_dump():
        return {**result, "reason": "mismatch"}

    examples = conn.execute("""SELECT id, lang, source_type, source_title, external_key, source_meta_json,
                                      sentence, translation_zh, reading_sentence, media_id
                               FROM examples WHERE word_id=? LIMIT 2""", (word_id,)).fetchall()
    if len(examples) != 1:
        return {**result, "reason": "ambiguous" if examples else "not_found"}
    example = examples[0]
    anchor = patch.example
    if (example["lang"] != patch.lang or example["source_type"] != anchor.source_type
            or example["source_title"] != anchor.source_title or (example["external_key"] or "") != anchor.external_key
            or not _unchanged_source(example, anchor)):
        return {**result, "reason": "source_changed"}
    result["example_id"] = example["id"]
    already = word["text"] == patch.new_word
    expected = anchor.sentence_after if already and anchor.sentence_after else anchor.before.sentence
    if example["sentence"] != expected or example["translation_zh"] != anchor.before.translation_zh:
        return {**result, "reason": "mismatch"}
    if already:
        return {**result, "status": "already"}

    if apply:
        # BEGIN IMMEDIATE keeps the collision and source checks valid for both updates.
        update = conn.execute("""UPDATE words SET text=? WHERE id=? AND lang=? AND text=? AND owner_user_id IS NULL""",
                              (patch.new_word, word_id, patch.lang, patch.word))
        if update.rowcount != 1:
            raise sqlite3.IntegrityError("Word changed during rename")
        if anchor.sentence_after:
            updated = conn.execute("UPDATE examples SET sentence=? WHERE id=? AND word_id=? AND sentence=?",
                                   (anchor.sentence_after, example["id"], word_id, anchor.before.sentence))
            if updated.rowcount != 1:
                raise sqlite3.IntegrityError("Example changed during rename")
    fields = ["text", "sentence"] if anchor.sentence_after else ["text"]
    return {**result, "status": "updated" if apply else "would_update", "fields": fields}


def correct_one(conn: sqlite3.Connection, patch: Correction, apply: bool) -> dict:
    result = {"deck_id": patch.deck_id, "word": patch.word, "status": "skipped"}
    candidates = conn.execute("""
        SELECT e.id, e.sentence, e.translation_zh, e.reading_sentence, e.media_id, e.source_meta_json
        FROM decks d JOIN deck_words dw ON dw.deck_id = d.id JOIN words w ON w.id = dw.word_id
        JOIN examples e ON e.word_id = w.id
        WHERE d.id = ? AND d.owner_user_id IS NULL AND d.category = ? AND d.lang = ?
          AND w.owner_user_id IS NULL AND w.lang = ? AND w.text = ?
          AND e.lang = ? AND e.source_type = ? AND e.source_title = ?
          AND coalesce(e.external_key, '') = ?
        """, (patch.deck_id, patch.category, patch.lang, patch.lang, patch.word, patch.lang, patch.source_type,
              patch.source_title, patch.external_key)).fetchall()
    before = patch.before.model_dump()
    after = before | patch.changes
    # A legacy import of the edited pack can leave *both* old and new rows. Never guess which ID to keep.
    anchored = [row for row in candidates if patch.external_key or
                any(row[field] in (before[field], after[field]) for field in TEXT_FIELDS)]
    if not anchored:
        return {**result, "reason": "mismatch" if candidates else "not_found"}
    if len(anchored) != 1:
        return {**result, "reason": "ambiguous"}
    row = anchored[0]
    result["example_id"] = row["id"]
    if not _unchanged_source(row, patch):
        return {**result, "reason": "source_changed"}
    if any(row[f] not in (before[f], after[f]) for f in TEXT_FIELDS):
        return {**result, "reason": "mismatch"}
    edits = {field: after[field] for field in TEXT_FIELDS if row[field] != after[field]}
    if not edits:
        return {**result, "status": "already"}
    if apply:
        assignments = ", ".join(f"{field} = ?" for field in edits)
        updated = conn.execute(f"UPDATE examples SET {assignments} WHERE id = ? AND sentence = ? AND translation_zh = ?",
                               (*edits.values(), row["id"], row["sentence"], row["translation_zh"]))
        if updated.rowcount != 1:
            raise sqlite3.IntegrityError("Example changed during correction")
    return {**result, "status": "updated" if apply else "would_update", "fields": list(edits)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, help="Existing kotobit.db (default: DATA_DIR/kotobit.db).")
    parser.add_argument("--round", type=int, choices=(1, 2, 3), default=1, dest="round_number",
                        help="Select the bundled errata release. Default: 1 (examples only).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report using a read-only connection (default).")
    mode.add_argument("--apply", action="store_true", help="Commit matching corrections in a single transaction.")
    args = parser.parse_args(argv)
    path = args.database or get_settings().DATA_DIR / "kotobit.db"
    try:
        releases = {1: (Manifest, PATCH), 2: (ContentManifest, ROUND_TWO), 3: (MultilingualManifest, ROUND_THREE)}
        model, path_to_patch = releases[args.round_number]
        manifest = model.model_validate_json(path_to_patch.read_bytes())
        uri = path.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            rows = [correct_one(conn, patch, args.apply) for patch in manifest.rows]
            if isinstance(manifest, ContentManifest):
                rows.extend(correct_word(conn, patch, args.apply) for patch in manifest.word_rows)
            if isinstance(manifest, MultilingualManifest):
                rows.extend(correct_rename(conn, patch, args.apply) for patch in manifest.renames)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Correction failed: {error}", file=sys.stderr)
        return 1
    counts = Counter(row["status"] for row in rows)
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "counts": dict(counts), "rows": rows},
                     ensure_ascii=False, indent=2))
    return 2 if counts["skipped"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
