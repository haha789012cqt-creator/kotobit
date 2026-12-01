"""SQLite persistence and thumbnail storage for private AI history."""

import json
import logging
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, NotRequired, TypedDict
from uuid import uuid4

from .catalog import JsonObject
from .config import get_settings
from .media_storage import MediaCapacityError, media_write
from .db import utc_timestamp
from .schemas import TranslationOptions

HistoryKind = Literal["translate", "image", "correct"]
MAX_UNSTARRED = 100
logger = logging.getLogger(__name__)


class HistoryItem(TypedDict):
    id: int
    kind: HistoryKind
    input_text: str
    target_lang: str
    thumbnail_url: str
    translation_options: NotRequired[TranslationOptions]
    result: JsonObject
    starred: bool
    created_at: str


class HistoryPage(TypedDict):
    items: list[HistoryItem]
    total: int


def _item(row: sqlite3.Row) -> HistoryItem:
    thumbnail = row["thumbnail_path"]
    result = json.loads(row["result_json"])
    item = HistoryItem(
        id=row["id"], kind=row["kind"], input_text=row["input_text"], target_lang=row["target_lang"],
        thumbnail_url=f"/media/{thumbnail}" if thumbnail else "", result=result,
        starred=bool(row["starred"]), created_at=row["created_at"],
    )
    if row["kind"] == "translate" and "translation_options" in result:
        item["translation_options"] = result.pop("translation_options")
    return item


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove AI history thumbnail: %s", type(exc).__name__)


def _remove_thumbnail(relative: str) -> None:
    if relative:
        _unlink(get_settings().DATA_DIR / "media" / relative)


def _save_thumbnail(user_id: int, data: bytes, extension: str) -> str:
    relative = f"history/u{user_id}/{uuid4().hex}.{extension}"
    root = get_settings().DATA_DIR
    target = root / "media" / relative
    try:
        with media_write(root, len(data)):
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
                try:
                    file.write(data)
                    file.close()
                    temporary.replace(target)
                finally:
                    _unlink(temporary)
    except MediaCapacityError:
        _unlink(target)
        return ""
    return relative


def record(
    conn: sqlite3.Connection, user_id: int, kind: HistoryKind, input_text: str, target_lang: str,
    result: Mapping[str, object], thumbnail: tuple[bytes, str] | None = None,
) -> None:
    result_json = json.dumps(result, ensure_ascii=False)
    relative = _save_thumbnail(user_id, *thumbnail) if thumbnail else ""
    try:
        with conn:
            conn.execute(
                """INSERT INTO ai_history (user_id, kind, input_text, target_lang, thumbnail_path, result_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (user_id, kind, input_text, target_lang, relative, result_json, utc_timestamp()),
            )
            pruned = conn.execute(
                """DELETE FROM ai_history WHERE id IN (
                       SELECT id FROM ai_history WHERE user_id = ? AND starred = 0
                       ORDER BY id DESC LIMIT -1 OFFSET ?
                   ) RETURNING thumbnail_path""", (user_id, MAX_UNSTARRED),
            ).fetchall()
    except Exception:
        _remove_thumbnail(relative)
        raise
    for row in pruned:
        _remove_thumbnail(row["thumbnail_path"])


def list_entries(
    conn: sqlite3.Connection, user_id: int, *, kind: HistoryKind | None, query: str,
    starred: bool | None, limit: int, offset: int,
) -> HistoryPage:
    filters = ["user_id = ?"]
    params: list[int | str] = [user_id]
    if kind is not None:
        filters.append("kind = ?")
        params.append(kind)
    if starred is not None:
        filters.append("starred = ?")
        params.append(int(starred))
    if query:
        conn.create_function("casefold", 1, str.casefold, deterministic=True)
        filters.append("(instr(casefold(input_text), ?) > 0 OR instr(casefold(result_json), ?) > 0)")
        folded = query.casefold()
        params.extend((folded, folded))
    where = " AND ".join(filters)
    with conn:
        conn.execute("BEGIN")
        total = conn.execute(f"SELECT count(*) FROM ai_history WHERE {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM ai_history WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?", (*params, limit, offset),
        ).fetchall()
    return HistoryPage(items=[_item(row) for row in rows], total=total)


def set_starred(conn: sqlite3.Connection, user_id: int, history_id: int, starred: bool) -> HistoryItem | None:
    with conn:
        row = conn.execute(
            "UPDATE ai_history SET starred = ? WHERE user_id = ? AND id = ? RETURNING *", (starred, user_id, history_id),
        ).fetchone()
    return _item(row) if row is not None else None


def delete_entry(conn: sqlite3.Connection, user_id: int, history_id: int) -> bool:
    with conn:
        row = conn.execute(
            "DELETE FROM ai_history WHERE user_id = ? AND id = ? RETURNING thumbnail_path", (user_id, history_id),
        ).fetchone()
    if row is None:
        return False
    _remove_thumbnail(row["thumbnail_path"])
    return True


def clear_entries(conn: sqlite3.Connection, user_id: int, include_starred: bool) -> None:
    with conn:
        rows = conn.execute(
            "DELETE FROM ai_history WHERE user_id = ? AND (? OR starred = 0) RETURNING thumbnail_path",
            (user_id, include_starred),
        ).fetchall()
    for row in rows:
        _remove_thumbnail(row["thumbnail_path"])
