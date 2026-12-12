import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from .config import BACKEND_DIR, get_settings

SEED_DECK_IDS = frozenset({"en-core-starter", "ja-core-starter"})

AUTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    permissions_json TEXT NOT NULL DEFAULT '[]',
    daily_ai_quota INTEGER NOT NULL DEFAULT 0 CHECK(daily_ai_quota >= -1),
    is_system INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    role_id TEXT NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    permissions_override_json TEXT,
    daily_ai_quota_override INTEGER CHECK(daily_ai_quota_override >= -1),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE INDEX IF NOT EXISTS users_by_role ON users(role_id);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS ai_usage_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feature TEXT NOT NULL,
    created_at TEXT NOT NULL,
    pending INTEGER NOT NULL DEFAULT 0 CHECK(pending IN (0, 1))
);
CREATE INDEX IF NOT EXISTS ai_usage_by_user_time ON ai_usage_logs(user_id, created_at);
"""

OWNER_COLUMN = "owner_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"
WORD_COLUMNS = f"""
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
    {OWNER_COLUMN},
    mnemonic_json TEXT NOT NULL DEFAULT '',
    dictionary_credit_json TEXT NOT NULL DEFAULT ''
"""
REVIEW_FIELDS = "state, stability, difficulty, reps, lapses, last_review_at, due_at"
READING_SOURCE_COLUMN = "source_kind TEXT NOT NULL DEFAULT 'ai' CHECK(source_kind IN ('ai', 'curated', 'custom'))"
READING_PASSAGE_COLUMNS = f"""
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lang TEXT NOT NULL CHECK(lang IN ('en', 'ja')),
    deck_id TEXT DEFAULT '',
    deck_name TEXT DEFAULT '',
    style TEXT NOT NULL DEFAULT 'dialogue',
    length TEXT NOT NULL DEFAULT 'short',
    {READING_SOURCE_COLUMN},
    source_label TEXT NOT NULL DEFAULT '',
    slug TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT 'intermediate',
    topic TEXT DEFAULT '',
    title TEXT NOT NULL,
    title_zh TEXT DEFAULT '',
    target_word_ids_json TEXT NOT NULL DEFAULT '[]',
    target_words_json TEXT NOT NULL DEFAULT '[]',
    episode_window_json TEXT,
    segments_json TEXT NOT NULL DEFAULT '[]',
    questions_json TEXT NOT NULL DEFAULT '[]',
    quiz_revision INTEGER NOT NULL DEFAULT 1,
    last_answers_json TEXT DEFAULT NULL,
    last_score INTEGER DEFAULT NULL,
    last_total INTEGER DEFAULT NULL,
    is_public INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    lang TEXT NOT NULL CHECK(lang IN ('en', 'ja', 'mixed')),
    category TEXT NOT NULL DEFAULT 'basic',
    cover_image TEXT DEFAULT '',
    meta_json TEXT DEFAULT '{{}}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    {OWNER_COLUMN}
);
CREATE TABLE IF NOT EXISTS words ({WORD_COLUMNS});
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
    video_path TEXT NOT NULL DEFAULT '',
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
    source_meta_json TEXT DEFAULT '{{}}',
    media_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    external_key TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS public_daily_scenes (
    study_date TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    example_id INTEGER NOT NULL REFERENCES examples(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS user_arcade (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    data TEXT NOT NULL,
    receipt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_word_notes (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    body TEXT NOT NULL CHECK(length(body) <= 1000),
    version INTEGER NOT NULL CHECK(version > 0),
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, word_id)
);
CREATE INDEX IF NOT EXISTS word_notes_by_word ON user_word_notes(word_id);
CREATE INDEX IF NOT EXISTS word_notes_by_time ON user_word_notes(user_id, updated_at DESC, word_id DESC);
CREATE TABLE IF NOT EXISTS user_beacon (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 4),
    last_day TEXT NOT NULL,
    hinted INTEGER NOT NULL DEFAULT 0,
    result TEXT CHECK(result IN ('known', 'missed', 'helped')),
    fixed INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0,
    request_id TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, day, word_id),
    UNIQUE (user_id, day, position)
);
CREATE INDEX IF NOT EXISTS user_beacon_by_word ON user_beacon(word_id, user_id, day);
CREATE TABLE IF NOT EXISTS user_review_states (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    state INTEGER NOT NULL DEFAULT 0,
    stability REAL NOT NULL DEFAULT 0.0,
    difficulty REAL NOT NULL DEFAULT 0.0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    last_review_at TEXT,
    due_at TEXT NOT NULL,
    PRIMARY KEY (user_id, word_id)
);
CREATE TABLE IF NOT EXISTS user_review_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK(rating IN (1, 2, 3, 4)),
    reviewed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_review_receipts (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    log_id INTEGER NOT NULL UNIQUE REFERENCES user_review_logs(id) ON DELETE CASCADE,
    result_json TEXT NOT NULL,
    PRIMARY KEY (user_id, request_id)
);
CREATE TABLE IF NOT EXISTS user_study_plans (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    active_deck_id TEXT NOT NULL DEFAULT '',
    daily_new_goal INTEGER NOT NULL DEFAULT 20 CHECK(daily_new_goal BETWEEN 1 AND 200),
    daily_review_goal INTEGER NOT NULL DEFAULT 40 CHECK(daily_review_goal BETWEEN 5 AND 500),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('translate', 'image', 'correct')),
    input_text TEXT NOT NULL DEFAULT '',
    target_lang TEXT NOT NULL DEFAULT 'zh',
    thumbnail_path TEXT NOT NULL DEFAULT '',
    result_json TEXT NOT NULL,
    starred INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ai_history_by_user ON ai_history(user_id, id DESC);
CREATE TABLE IF NOT EXISTS reading_passages ({READING_PASSAGE_COLUMNS});
CREATE INDEX IF NOT EXISTS reading_passages_by_user ON reading_passages(user_id, id DESC);
CREATE INDEX IF NOT EXISTS reading_passages_public ON reading_passages(is_public, id DESC);
CREATE INDEX IF NOT EXISTS deck_words_by_word ON deck_words(word_id);
CREATE INDEX IF NOT EXISTS deck_words_by_deck_order ON deck_words(deck_id, sort_order, word_id);
CREATE INDEX IF NOT EXISTS examples_by_sentence ON examples(word_id, sentence);
CREATE UNIQUE INDEX IF NOT EXISTS examples_by_key
    ON examples(word_id, external_key) WHERE external_key <> '';
CREATE INDEX IF NOT EXISTS examples_by_media ON examples(media_id);
CREATE INDEX IF NOT EXISTS user_review_states_by_word ON user_review_states(word_id);
CREATE INDEX IF NOT EXISTS user_review_logs_by_word ON user_review_logs(word_id);
CREATE INDEX IF NOT EXISTS user_review_logs_by_user_time ON user_review_logs(user_id, reviewed_at);
CREATE INDEX IF NOT EXISTS user_review_logs_by_user_word_time ON user_review_logs(user_id, word_id, reviewed_at);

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
"""

WORD_SEARCH_SCHEMA = (
    """CREATE VIRTUAL TABLE IF NOT EXISTS words_fts USING fts5(
        text, reading, meaning_zh, meaning_en, content='words', content_rowid='id', tokenize='trigram'
    )""",
    """CREATE TRIGGER IF NOT EXISTS words_ai AFTER INSERT ON words BEGIN
        INSERT INTO words_fts(rowid, text, reading, meaning_zh, meaning_en)
        VALUES (new.id, new.text, new.reading, new.meaning_zh, new.meaning_en);
    END""",
    """CREATE TRIGGER IF NOT EXISTS words_ad AFTER DELETE ON words BEGIN
        INSERT INTO words_fts(words_fts, rowid, text, reading, meaning_zh, meaning_en)
        VALUES ('delete', old.id, old.text, old.reading, old.meaning_zh, old.meaning_en);
    END""",
    """CREATE TRIGGER IF NOT EXISTS words_au AFTER UPDATE OF id, text, reading, meaning_zh, meaning_en ON words
    WHEN old.id IS NOT new.id OR old.text IS NOT new.text OR old.reading IS NOT new.reading
        OR old.meaning_zh IS NOT new.meaning_zh OR old.meaning_en IS NOT new.meaning_en BEGIN
        INSERT INTO words_fts(words_fts, rowid, text, reading, meaning_zh, meaning_en)
        VALUES ('delete', old.id, old.text, old.reading, old.meaning_zh, old.meaning_en);
        INSERT INTO words_fts(rowid, text, reading, meaning_zh, meaning_en)
        VALUES (new.id, new.text, new.reading, new.meaning_zh, new.meaning_en);
    END""",
)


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


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row["name"] == column for row in conn.execute(f"PRAGMA table_info({table})"))


def _migrate_catalog(conn: sqlite3.Connection) -> None:
    """Rebuild the legacy words table without cascading into its children."""
    conn.execute("DROP TRIGGER IF EXISTS words_ai")
    if not _has_column(conn, "words", "mnemonic_json"):
        conn.execute("ALTER TABLE words ADD COLUMN mnemonic_json TEXT NOT NULL DEFAULT ''")
    if not _has_column(conn, "words", "dictionary_credit_json"):
        conn.execute("ALTER TABLE words ADD COLUMN dictionary_credit_json TEXT NOT NULL DEFAULT ''")
    if not _has_column(conn, "decks", "owner_user_id"):
        conn.execute(f"ALTER TABLE decks ADD COLUMN {OWNER_COLUMN}")
    if not _has_column(conn, "words", "owner_user_id"):
        sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'words'").fetchone()
        columns = ("id, lang, text, reading, pitch_or_pos, meaning_zh, meaning_en, register_tag, notes, "
                   "tags_json, created_at, updated_at, mnemonic_json, dictionary_credit_json")
        conn.execute(f"CREATE TABLE words_v2 ({WORD_COLUMNS})")
        conn.execute(f"INSERT INTO words_v2 ({columns}) SELECT {columns} FROM words")
        conn.execute("DROP TABLE words")
        conn.execute("ALTER TABLE words_v2 RENAME TO words")
        if sequence:
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'words'")
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('words', ?)", (sequence[0],))


def _init_word_search(conn: sqlite3.Connection) -> None:
    for statement in WORD_SEARCH_SCHEMA:
        conn.execute(statement)
    words, indexed = conn.execute(
        "SELECT (SELECT count(*) FROM words), (SELECT count(*) FROM words_fts_docsize)"
    ).fetchone()
    if words and words != indexed:
        conn.execute("INSERT INTO words_fts(words_fts) VALUES('rebuild')")


def _migrate_reading(conn: sqlite3.Connection) -> None:
    columns = {
        "length": "length TEXT NOT NULL DEFAULT 'short'",
        "source_kind": READING_SOURCE_COLUMN,
        "episode_window_json": "episode_window_json TEXT",
        "quiz_revision": "quiz_revision INTEGER NOT NULL DEFAULT 1",
        "source_label": "source_label TEXT NOT NULL DEFAULT ''",
        "slug": "slug TEXT NOT NULL DEFAULT ''",
    }
    for name, declaration in columns.items():
        if not _has_column(conn, "reading_passages", name):
            conn.execute(f"ALTER TABLE reading_passages ADD COLUMN {declaration}")
    table_sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'reading_passages'").fetchone()[0]
    if "'custom'" not in table_sql:
        sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'reading_passages'").fetchone()
        indexes = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'reading_passages' "
                               "AND sql IS NOT NULL").fetchall()
        conn.execute(f"CREATE TABLE reading_passages_v2 ({READING_PASSAGE_COLUMNS})")
        fields = ", ".join(row["name"] for row in conn.execute("PRAGMA table_info(reading_passages_v2)"))
        conn.execute(f"INSERT INTO reading_passages_v2 ({fields}) SELECT {fields} FROM reading_passages")
        conn.execute("DROP TABLE reading_passages")
        conn.execute("ALTER TABLE reading_passages_v2 RENAME TO reading_passages")
        if sequence:
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'reading_passages'")
            conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES ('reading_passages', ?)", (sequence[0],))
        for index in indexes:
            conn.execute(index["sql"])
    conn.execute("""CREATE TABLE IF NOT EXISTS reading_quiz_attempts (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        passage_id INTEGER NOT NULL REFERENCES reading_passages(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL, answers_json TEXT NOT NULL, score INTEGER NOT NULL,
        total INTEGER NOT NULL, completed_at TEXT NOT NULL,
        PRIMARY KEY (user_id, passage_id, revision)
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS reading_attempts_by_passage ON reading_quiz_attempts(passage_id)")
    # Older versions kept the owner's answers on the passage itself.
    conn.execute("""INSERT INTO reading_quiz_attempts(user_id,passage_id,revision,answers_json,score,total,completed_at)
        SELECT user_id,id,quiz_revision,last_answers_json,last_score,last_total,updated_at FROM reading_passages
        WHERE last_answers_json IS NOT NULL AND last_score IS NOT NULL AND last_total IS NOT NULL
        ON CONFLICT(user_id,passage_id,revision) DO UPDATE SET answers_json=excluded.answers_json,
        score=excluded.score,total=excluded.total,completed_at=excluded.completed_at
        WHERE excluded.completed_at > reading_quiz_attempts.completed_at
          AND excluded.answers_json <> reading_quiz_attempts.answers_json""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS reading_questions_revised AFTER UPDATE OF questions_json ON reading_passages
        WHEN json(OLD.questions_json) <> json(NEW.questions_json)
        BEGIN
            UPDATE reading_passages SET quiz_revision = OLD.quiz_revision + 1,
                   last_answers_json = NULL, last_score = NULL, last_total = NULL WHERE id = NEW.id;
        END""")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS reading_passages_slug_unique ON reading_passages(slug) "
                 "WHERE slug <> ''")


def init_db() -> None:
    get_settings().media_dir
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            with conn:
                conn.executescript(f"BEGIN IMMEDIATE;\n{AUTH_SCHEMA}\n{SCHEMA}")
                _migrate_catalog(conn)
                if not _has_column(conn, "media_assets", "video_path"):
                    conn.execute("ALTER TABLE media_assets ADD COLUMN video_path TEXT NOT NULL DEFAULT ''")
                _migrate_reading(conn)
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS words_public_unique ON words(lang, text) "
                             "WHERE owner_user_id IS NULL")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS words_private_unique ON words(owner_user_id, lang, text) "
                             "WHERE owner_user_id IS NOT NULL")
                conn.execute("CREATE INDEX IF NOT EXISTS decks_by_owner ON decks(owner_user_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS words_by_lang_owner ON words(lang, owner_user_id, id)")
                conn.execute("CREATE INDEX IF NOT EXISTS words_by_lang_lower_text ON words(lang, lower(text))")
                _init_word_search(conn)
                if conn.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.IntegrityError("Foreign key violation during database initialization")
        finally:
            conn.execute("PRAGMA foreign_keys = ON")


def personal_deck_id(user_id: int) -> str:
    return f"saved-u{user_id}"


def reserved_deck_id(deck_id: str) -> bool:
    return deck_id == "custom-saved" or re.fullmatch(r"saved-u[0-9]+", deck_id) is not None


def ensure_personal_deck(conn: sqlite3.Connection, user_id: int) -> None:
    now = utc_timestamp()
    conn.execute(
        """INSERT INTO decks (id, name, lang, category, owner_user_id, created_at, updated_at)
           VALUES (?, '我的生词本', 'mixed', 'custom', ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
        (personal_deck_id(user_id), user_id, now, now),
    )


def _migrate_legacy_review(conn: sqlite3.Connection, admin_id: int) -> None:
    if conn.execute("SELECT 1 FROM user_review_states LIMIT 1").fetchone():
        return
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'review_states'").fetchone():
        conn.execute(f"INSERT INTO user_review_states(user_id, word_id, {REVIEW_FIELDS}) "
                     f"SELECT ?, word_id, {REVIEW_FIELDS} FROM review_states", (admin_id,))
        conn.execute("DROP TABLE review_states")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'review_logs'").fetchone():
        conn.execute("INSERT INTO user_review_logs(user_id, word_id, rating, reviewed_at) "
                     "SELECT ?, word_id, rating, reviewed_at FROM review_logs ORDER BY id", (admin_id,))
        conn.execute("DROP TABLE review_logs")


def _claim_legacy_saved_deck(conn: sqlite3.Connection, admin_id: int) -> None:
    if not conn.execute("UPDATE decks SET owner_user_id = ? WHERE id = 'custom-saved' AND owner_user_id IS NULL",
                        (admin_id,)).rowcount:
        return
    conn.execute(
        """UPDATE words SET owner_user_id = ? WHERE owner_user_id IS NULL AND id IN (
               SELECT word_id FROM deck_words WHERE deck_id = 'custom-saved'
           ) AND NOT EXISTS (
               SELECT 1 FROM deck_words JOIN decks ON decks.id = deck_words.deck_id
               WHERE deck_words.word_id = words.id AND decks.owner_user_id IS NULL
           )""", (admin_id,),
    )


def seed_if_empty() -> None:
    from .auth import seed_auth
    from .packs import import_pack_dict

    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        admin_id = seed_auth(conn)
        if admin_id is not None:
            _claim_legacy_saved_deck(conn, admin_id)
            _migrate_legacy_review(conn, admin_id)
        conn.execute("DELETE FROM ai_usage_logs WHERE pending = 1")
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_timestamp(),))
        if not conn.execute("SELECT 1 FROM words WHERE owner_user_id IS NULL LIMIT 1").fetchone():
            for pack_path in sorted((BACKEND_DIR / "seed").glob("*.json")):
                import_pack_dict(conn, json.loads(pack_path.read_text(encoding="utf-8")))
