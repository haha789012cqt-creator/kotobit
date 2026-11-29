import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from .config import BACKEND_DIR, get_settings

CUSTOM_DECK_ID = "custom-saved"

SCHEMA = """
CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    lang TEXT NOT NULL CHECK(lang IN ('en', 'ja', 'mixed')),
    category TEXT NOT NULL DEFAULT 'basic',
    cover_image TEXT DEFAULT '',
    meta_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lang TEXT NOT NULL CHECK(lang IN ('en', 'ja')),
    text TEXT NOT NULL,
    reading TEXT DEFAULT '',
    pitch_or_pos TEXT DEFAULT '',
    meaning_zh TEXT NOT NULL,
    meaning_en TEXT DEFAULT '',
    register_tag TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    tags_json TEXT DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(lang, text)
);
CREATE TABLE IF NOT EXISTS deck_words (
    deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    sort_order INTEGER DEFAULT 0,
    PRIMARY KEY (deck_id, word_id)
);
CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    audio_path TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    duration_ms INTEGER DEFAULT 0,
    mime_audio TEXT DEFAULT 'audio/mpeg',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS examples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    lang TEXT NOT NULL CHECK(lang IN ('en', 'ja')),
    source_type TEXT NOT NULL DEFAULT 'real_life',
    sentence TEXT NOT NULL,
    reading_sentence TEXT DEFAULT '',
    translation_zh TEXT NOT NULL,
    source_title TEXT DEFAULT '',
    source_meta_json TEXT DEFAULT '{}',
    media_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    external_key TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_states (
    word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    state INTEGER NOT NULL DEFAULT 0,
    stability REAL NOT NULL DEFAULT 0.0,
    difficulty REAL NOT NULL DEFAULT 0.0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    last_review_at TEXT,
    due_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK(rating IN (1, 2, 3, 4)),
    reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deck_words_by_word ON deck_words(word_id);
CREATE INDEX IF NOT EXISTS examples_by_sentence ON examples(word_id, sentence);
CREATE UNIQUE INDEX IF NOT EXISTS examples_by_key
    ON examples(word_id, external_key) WHERE external_key <> '';
CREATE INDEX IF NOT EXISTS examples_by_media ON examples(media_id);
CREATE INDEX IF NOT EXISTS review_states_by_due ON review_states(due_at) WHERE state <> 0;
CREATE INDEX IF NOT EXISTS review_logs_by_word ON review_logs(word_id);
CREATE INDEX IF NOT EXISTS review_logs_by_time ON review_logs(reviewed_at);

CREATE VIRTUAL TABLE IF NOT EXISTS examples_fts USING fts5(
    sentence, translation_zh, source_title, content='examples', content_rowid='id', tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS examples_ai AFTER INSERT ON examples BEGIN
    INSERT INTO examples_fts(rowid, sentence, translation_zh, source_title)
    VALUES (new.id, new.sentence, new.translation_zh, new.source_title);
END;
CREATE TRIGGER IF NOT EXISTS examples_ad AFTER DELETE ON examples BEGIN
    INSERT INTO examples_fts(examples_fts, rowid, sentence, translation_zh, source_title)
    VALUES ('delete', old.id, old.sentence, old.translation_zh, old.source_title);
END;
CREATE TRIGGER IF NOT EXISTS examples_au AFTER UPDATE ON examples BEGIN
    INSERT INTO examples_fts(examples_fts, rowid, sentence, translation_zh, source_title)
    VALUES ('delete', old.id, old.sentence, old.translation_zh, old.source_title);
    INSERT INTO examples_fts(rowid, sentence, translation_zh, source_title)
    VALUES (new.id, new.sentence, new.translation_zh, new.source_title);
END;
CREATE TRIGGER IF NOT EXISTS words_ai AFTER INSERT ON words BEGIN
    INSERT INTO review_states(word_id, due_at) VALUES (new.id, new.created_at);
END;
"""


def utc_timestamp(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="microseconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(get_settings().db_path, check_same_thread=False)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def get_db() -> Iterator[sqlite3.Connection]:
    with connect() as conn:
        yield conn


def init_db() -> None:
    get_settings().media_dir
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}\nCOMMIT;")


def seed_if_empty() -> None:
    from .packs import import_pack_dict

    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = utc_timestamp()
        conn.execute(
            """INSERT INTO decks (id, name, lang, category, created_at, updated_at)
               VALUES (?, '我的生词本', 'mixed', 'custom', ?, ?) ON CONFLICT(id) DO NOTHING""",
            (CUSTOM_DECK_ID, now, now),
        )
        if not conn.execute("SELECT 1 FROM words LIMIT 1").fetchone():
            for pack_path in sorted((BACKEND_DIR / "seed").glob("*.json")):
                import_pack_dict(conn, json.loads(pack_path.read_text(encoding="utf-8")))
