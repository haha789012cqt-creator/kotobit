"""Apply reviewed corrections to existing public Japanese example IDs."""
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
from .schemas import Slug

TEXT_FIELDS = ("sentence", "translation_zh")
TextField = Literal["sentence", "translation_zh"]
PATCH = Path(__file__).with_name("errata") / "anime-examples-20261201.json"


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentence: str
    translation_zh: str


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deck_id: Slug
    word_number: int = Field(gt=0)
    word: str = Field(min_length=1)
    source_title: str = Field(min_length=1)
    source_meta: dict[str, JsonValue]
    external_key: str
    before: Pair
    changes: dict[TextField, str] = Field(min_length=1)
    reason: dict[TextField, str]

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if self.reason.keys() != self.changes.keys():
            raise ValueError("Every corrected field needs its reason")
        if any(not value.strip() or value == getattr(self.before, field) for field, value in self.changes.items()):
            raise ValueError("Every replacement must contain changed text")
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


def correct_one(conn: sqlite3.Connection, patch: Correction, apply: bool) -> dict:
    result = {"deck_id": patch.deck_id, "word": patch.word, "status": "skipped"}
    candidates = conn.execute("""
        SELECT e.id, e.sentence, e.translation_zh, e.reading_sentence, e.media_id, e.source_meta_json
        FROM decks d JOIN deck_words dw ON dw.deck_id = d.id JOIN words w ON w.id = dw.word_id
        JOIN examples e ON e.word_id = w.id
        WHERE d.id = ? AND d.owner_user_id IS NULL AND d.category = 'anime' AND d.lang = 'ja'
          AND w.owner_user_id IS NULL AND w.lang = 'ja' AND w.text = ?
          AND e.lang = 'ja' AND e.source_type = 'anime' AND e.source_title = ?
          AND coalesce(e.external_key, '') = ?
        """, (patch.deck_id, patch.word, patch.source_title, patch.external_key)).fetchall()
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
    try:
        meta = json.loads(row["source_meta_json"] or "{}")
    except ValueError:
        return {**result, "reason": "source_changed"}
    if meta != patch.source_meta or row["reading_sentence"] or row["media_id"] is not None:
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report using a read-only connection (default).")
    mode.add_argument("--apply", action="store_true", help="Commit matching corrections in a single transaction.")
    args = parser.parse_args(argv)
    path = args.database or get_settings().DATA_DIR / "kotobit.db"
    try:
        manifest = Manifest.model_validate_json(PATCH.read_bytes())
        uri = path.resolve().as_uri() + ("?mode=rw" if args.apply else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            rows = [correct_one(conn, patch, args.apply) for patch in manifest.rows]
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Correction failed: {error}", file=sys.stderr)
        return 1
    counts = Counter(row["status"] for row in rows)
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "counts": dict(counts), "rows": rows},
                     ensure_ascii=False, indent=2))
    return 2 if counts["skipped"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
