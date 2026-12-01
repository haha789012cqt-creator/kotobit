"""Select one installed public anime scene per Shanghai study day."""
import sqlite3
from datetime import date, datetime, timedelta
from math import ceil
from pathlib import Path
from stat import S_ISREG
from typing import Literal, TypedDict

from .auth import study_day_start
from .packs import safe_relative_path


class SceneChoice(TypedDict):
    deck_id: str
    deck_name: str
    word: str
    example_id: int
    duration_ms: int
    audio_kind: Literal["original", "narration"]


class DailyScene(SceneChoice):
    study_date: str
    expires_in: int


PUBLIC_SCENES = """
    SELECT d.id AS deck_id,d.name AS deck_name,w.text AS word,e.id AS example_id,
           m.video_path,m.duration_ms,json_extract(e.source_meta_json,'$.audio_source') AS audio_source
    FROM media_assets m JOIN examples e ON e.media_id=m.id
    JOIN words w ON w.id=e.word_id JOIN deck_words dw ON dw.word_id=w.id JOIN decks d ON d.id=dw.deck_id
    WHERE d.owner_user_id IS NULL AND w.owner_user_id IS NULL AND w.lang='ja' AND d.category='anime'
      AND e.source_type='anime' AND json_extract(d.meta_json,'$.has_local_video') = 1
      AND m.duration_ms > 0 AND m.video_path GLOB 'clips/*/*.mp4'
      AND instr(m.video_path,'clips/' || d.id || '/') = 1
"""


def _ready(row: sqlite3.Row, media_dir: Path) -> SceneChoice | None:
    source = row["audio_source"]
    if not isinstance(source, str):
        return None
    kind: Literal["original", "narration"]
    if "合成" in source:
        kind = "narration"
    elif "原声" in source:
        kind = "original"
    else:
        return None
    try:
        info = (media_dir / safe_relative_path(row["video_path"])).stat()
    except (ValueError, OSError):
        return None
    if not S_ISREG(info.st_mode) or not info.st_size:
        return None
    return SceneChoice(deck_id=row["deck_id"], deck_name=row["deck_name"], word=row["word"],
                       example_id=row["example_id"], duration_ms=row["duration_ms"], audio_kind=kind)


def _current(conn: sqlite3.Connection, media_dir: Path, day: date) -> SceneChoice | None:
    row = conn.execute(PUBLIC_SCENES + """ AND (d.id,e.id) = (
        SELECT deck_id,example_id FROM public_daily_scenes WHERE study_date=?)""", (day.isoformat(),)).fetchone()
    return _ready(row, media_dir) if row else None


def _choose(conn: sqlite3.Connection, media_dir: Path, day: date) -> SceneChoice | None:
    # A clip shared by several word cards gets one place in the rotation.
    candidates: dict[str, SceneChoice] = {}
    for row in conn.execute(PUBLIC_SCENES + " ORDER BY d.id, e.id"):
        path = row["video_path"]
        if path not in candidates and (candidate := _ready(row, media_dir)):
            candidates[path] = candidate
    originals = [path for path, item in candidates.items() if item["audio_kind"] == "original"]
    pool = originals or list(candidates)
    if not pool:
        return None
    previous = conn.execute("""SELECT m.video_path FROM public_daily_scenes p JOIN examples e ON e.id=p.example_id
        JOIN media_assets m ON m.id=e.media_id WHERE p.study_date=?""", ((day - timedelta(days=1)).isoformat(),)).fetchone()
    index = day.toordinal() % len(pool)
    if len(pool) > 1 and previous and previous[0] == pool[index]:
        index = (index + 1) % len(pool)
    choice = candidates[pool[index]]
    conn.execute("""INSERT INTO public_daily_scenes(study_date,deck_id,example_id) VALUES (?,?,?)
        ON CONFLICT(study_date) DO UPDATE SET deck_id=excluded.deck_id, example_id=excluded.example_id""",
        (day.isoformat(), choice["deck_id"], choice["example_id"]))
    return choice


def daily_scene(conn: sqlite3.Connection, media_dir: Path, now: datetime) -> DailyScene | None:
    midnight = study_day_start(now)
    day = midnight.date()
    selected = _current(conn, media_dir, day)
    if selected is None:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            selected = _current(conn, media_dir, day) or _choose(conn, media_dir, day)
    if selected is None:
        return None
    lifetime = ceil((midnight + timedelta(days=1) - now).total_seconds())
    return DailyScene(**selected, study_date=day.isoformat(), expires_in=max(1, lifetime))
