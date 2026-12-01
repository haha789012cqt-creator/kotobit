import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any, Literal, TypedDict
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field

from .catalog import EXAMPLE_SELECT, VISIBLE_DECK, VISIBLE_WORD, attach_word, deck_summary, save_deck, upsert_example, upsert_word
from .db import reserved_deck_id, utc_timestamp
from .schemas import MAX_SQLITE_INTEGER, Category, DeckCreate, DictionaryCredit, ExampleCreate, WordInput

MediaExtractor = Callable[[str], str]


class PackReport(TypedDict):
    deck_id: str
    words_upserted: int
    examples_upserted: int
    media_saved: int


class PackDeck(DeckCreate):
    category: Category = "basic"


class PackMedia(BaseModel):
    audio: str = ""
    image: str = ""
    video: str | None = None
    duration_ms: int = Field(default=0, ge=0, le=MAX_SQLITE_INTEGER)
    mime_audio: str = "audio/mpeg"


class PackExample(ExampleCreate):
    media: PackMedia | None = None


class PackWord(WordInput):
    examples: list[PackExample] = Field(default_factory=list)


class Pack(BaseModel):
    schema_version: Literal["kotobit-pack-v1"] = Field(alias="schema")
    deck: PackDeck
    words: list[PackWord]


def safe_relative_path(path: str) -> str:
    parsed = PurePosixPath(path)
    if (not parsed.parts or parsed.is_absolute() or ".." in parsed.parts
            or any(char in path for char in ("\\", ":", "\x00"))):
        raise ValueError("Expected a relative media path")
    if any(len(segment.encode("utf-8")) > 255 for segment in parsed.parts):
        raise ValueError("Media path component is too long")
    return parsed.as_posix()


def _save_media(
    conn: sqlite3.Connection, media: PackMedia, extractor: MediaExtractor, identity: str,
) -> str | None:
    def extract(path: str | None, suffixes: set[str]) -> str:
        if not path:
            return ""
        relative = safe_relative_path(path)
        if PurePosixPath(relative).suffix.lower() not in suffixes:
            raise ValueError("Unsupported media type in content pack")
        return safe_relative_path(extractor(relative))

    audio = extract(media.audio, {".mp3", ".ogg", ".opus", ".m4a", ".wav"})
    image = extract(media.image, {".webp", ".jpg", ".jpeg", ".png"})
    video = extract(media.video, {".mp4"})
    asset_id = str(uuid5(NAMESPACE_URL, identity))
    columns = {"audio": "audio_path", "image": "image_path", "video": "video_path",
               "duration_ms": "duration_ms", "mime_audio": "mime_audio"}
    values = {"asset_id": asset_id, "audio_path": audio, "image_path": image, "video_path": video,
              "duration_ms": media.duration_ms, "mime_audio": media.mime_audio}
    # Older manifests omit newer media slots. Only explicitly supplied fields edit an existing asset.
    updates = [f"{column} = :{column}" for field, column in columns.items() if field in media.model_fields_set]
    if updates:
        updated = conn.execute(f"UPDATE media_assets SET {', '.join(updates)} WHERE id = :asset_id", values)
        if updated.rowcount:
            return asset_id
    if not (audio or image or video):
        return None
    conn.execute(
        """INSERT INTO media_assets(id, audio_path, image_path, video_path, duration_ms, mime_audio, created_at)
           VALUES (:asset_id, :audio_path, :image_path, :video_path, :duration_ms, :mime_audio, :created_at)""",
        {**values, "created_at": utc_timestamp()},
    )
    return asset_id


def import_pack_dict(
    conn: sqlite3.Connection, pack_data: dict[str, Any], media_extractor: MediaExtractor | None = None,
    *, owner_user_id: int | None = None, keep_existing_words: bool = False,
) -> PackReport:
    """Import one pack atomically in SQLite. The extractor maps a pack path to a saved media-relative path."""
    pack = Pack.model_validate(pack_data)
    if reserved_deck_id(pack.deck.id):
        raise ValueError("The deck ID is reserved")
    report = PackReport(deck_id=pack.deck.id, words_upserted=0, examples_upserted=0, media_saved=0)
    conn.execute("SAVEPOINT import_pack")
    try:
        save_deck(conn, pack.deck, pack.deck.category, owner_user_id=owner_user_id, upsert=True)
        for order, word in enumerate(pack.words):
            word_id = upsert_word(conn, word, owner_user_id=owner_user_id, keep_existing_words=keep_existing_words)
            attach_word(conn, pack.deck.id, word_id, order)
            report["words_upserted"] += 1
            for example in word.examples:
                asset_id = None
                if example.media and media_extractor:
                    identity = f"kotobit:{pack.deck.id}:{word_id}:{example.external_key or example.sentence}"
                    asset_id = _save_media(conn, example.media, media_extractor, identity)
                    report["media_saved"] += int(asset_id is not None)
                upsert_example(conn, word_id, word.lang, example, asset_id)
                report["examples_upserted"] += 1
    except BaseException:
        conn.execute("ROLLBACK TO import_pack")
        raise
    finally:
        conn.execute("RELEASE import_pack")
    return report


def _export_notes(row: sqlite3.Row) -> str:
    notes = row["notes"] or ""
    if row["dictionary_credit_json"]:
        credit = DictionaryCredit.model_validate_json(row["dictionary_credit_json"]).note()
        if credit not in notes:
            return f"{notes}\n\n{credit}" if notes else credit
    return notes


def export_pack(conn: sqlite3.Connection, deck_id: str, user_id: int) -> Pack | None:
    """Read a consistent catalog snapshot without binary media or review data."""
    conn.execute("BEGIN")
    deck = conn.execute(f"SELECT * FROM decks d WHERE id = ? AND {VISIBLE_DECK}", (deck_id, user_id)).fetchone()
    if deck is None:
        return None
    examples: dict[int, list[PackExample]] = defaultdict(list)
    for row in conn.execute(
        f"""{EXAMPLE_SELECT} JOIN deck_words dw ON dw.word_id = e.word_id JOIN words w ON w.id = dw.word_id
            WHERE dw.deck_id = ? AND {VISIBLE_WORD} ORDER BY e.id""", (deck_id, user_id),
    ):
        fields = dict(row, source_meta=json.loads(row["source_meta_json"]))
        if row["audio_path"] or row["image_path"] or row["video_path"]:
            fields["media"] = PackMedia(audio=row["audio_path"], image=row["image_path"],
                                        video=row["video_path"] or None, duration_ms=row["duration_ms"],
                                        mime_audio=row["mime_audio"])
        examples[row["word_id"]].append(PackExample.model_validate(fields))
    words = [PackWord.model_validate(dict(row, notes=_export_notes(row), tags=json.loads(row["tags_json"]), examples=examples[row["id"]]))
             for row in conn.execute(
                 f"""SELECT w.* FROM words AS w JOIN deck_words AS dw ON w.id = dw.word_id
                     WHERE dw.deck_id = ? AND {VISIBLE_WORD} ORDER BY dw.sort_order, w.id""", (deck_id, user_id),
             )]
    return Pack(schema="kotobit-pack-v1", deck=PackDeck.model_validate(deck_summary(deck)), words=words)
