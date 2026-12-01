"""Free-space accounting for media on the persistent data volume."""
import errno
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from filelock import FileLock

from .config import get_settings


class MediaCapacityError(OSError):
    def __init__(self) -> None:
        super().__init__("媒体存储空间不足，无法写入新媒体。")


class StorageStatus(TypedDict):
    free_bytes: int
    reserve_bytes: int
    media_available_bytes: int


def storage_status(data_dir: Path) -> StorageStatus:
    free = shutil.disk_usage(data_dir).free
    reserve = get_settings().MEDIA_MIN_FREE_BYTES
    return StorageStatus(free_bytes=free, reserve_bytes=reserve, media_available_bytes=max(0, free - reserve))


def require_media_space(data_dir: Path, size: int) -> None:
    status = storage_status(data_dir)
    if status["free_bytes"] - size < status["reserve_bytes"]:
        raise MediaCapacityError()


@contextmanager
def capacity_errors() -> Iterator[None]:
    try:
        yield
    except OSError as exc:
        if exc.errno in {errno.ENOSPC, getattr(errno, "EDQUOT", -1)}:
            raise MediaCapacityError() from exc
        raise
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            raise MediaCapacityError() from exc
        raise


@contextmanager
def media_write(data_dir: Path, size: int) -> Iterator[None]:
    # All workers, including the CLI importer, check and write under the same volume-local lock.
    with capacity_errors(), FileLock(data_dir / ".media-write.lock"):
        require_media_space(data_dir, size)
        yield
        # Filesystem blocks and directory entries can occupy more than the payload.
        require_media_space(data_dir, 0)
