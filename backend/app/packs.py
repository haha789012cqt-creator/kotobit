import sqlite3
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any, Literal, TypedDict
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field

from .catalog import attach_word, save_deck, upsert_example, upsert_word
from .db import CUSTOM_DECK_ID, utc_timestamp
from .schemas import Category, DeckCreate, ExampleCreate, WordInput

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
    duration_ms: int = Field(default=0, ge=0)
    mime_audio: str = "audio/mpeg"


class PackExample(ExampleCreate):
    media: PackMedia | None = None


class PackWord(WordInput):
    examples: list[PackExample] = Field(default_factory=list)


class Pack(BaseModel):
    schema_version: Literal["kotobit-pack-v1"] = Field(alias="schema")
    deck: PackDeck
    words: list[PackWord]


def _relative_path(path: str) -> str:
    parsed = PurePosixPath(path)
    if not parsed.parts or parsed.is_absolute() or ".." in parsed.parts or "\\" in path or "\x00" in path:
        raise ValueError("Expected a relative media path")
    return parsed.as_posix()


def _save_media(
    conn: sqlite3.Connection, media: PackMedia, extractor: MediaExtractor, identity: str,
) -> str | None:
    audio = _relative_path(extractor(_relative_path(media.audio))) if media.audio else ""
    image = _relative_path(extractor(_relative_path(media.image))) if media.image else ""
    if not audio and not image:
        return None
    asset_id = str(uuid5(NAMESPACE_URL, identity))
    conn.execute(
        """INSERT INTO media_assets(id, audio_path, image_path, duration_ms, mime_audio, created_at)
           VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET audio_path = excluded.audio_path,
           image_path = excluded.image_path, duration_ms = excluded.duration_ms, mime_audio = excluded.mime_audio""",
        (asset_id, audio, image, media.duration_ms, media.mime_audio, utc_timestamp()),
    )
    return asset_id


def import_pack_dict(
    conn: sqlite3.Connection, pack_data: dict[str, Any], media_extractor: MediaExtractor | None = None,
) -> PackReport:
    """Import one pack atomically in SQLite. The extractor maps a pack path to a saved media-relative path."""
    pack = Pack.model_validate(pack_data)
    if pack.deck.id == CUSTOM_DECK_ID:
        raise ValueError("The custom-saved deck ID is reserved")
    report = PackReport(deck_id=pack.deck.id, words_upserted=0, examples_upserted=0, media_saved=0)
    conn.execute("SAVEPOINT import_pack")
    try:
        save_deck(conn, pack.deck, pack.deck.category, upsert=True)
        for order, word in enumerate(pack.words):
            word_id = upsert_word(conn, word)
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
