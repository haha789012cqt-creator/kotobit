"""Validate pack archives and coordinate media publication with the SQLite import."""

import json
import math
import shutil
import sqlite3
import stat
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import BinaryIO, Never
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from pydantic import TypeAdapter

from .catalog import JsonObject
from .media_storage import capacity_errors, media_write
from .packs import PackReport, import_pack_dict, safe_relative_path
from .schemas import Slug

MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED_BYTES = 60 * 1024**2
DECK_SLUG: TypeAdapter[str] = TypeAdapter(Slug)


def _reject_constant(value: str) -> Never:
    raise ValueError(f"Invalid JSON constant: {value}")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("JSON number is out of range")
    return value


def read_pack(file: BinaryIO) -> JsonObject:
    data = json.load(file, parse_constant=_reject_constant, parse_float=_finite_float)
    if not isinstance(data, dict):
        raise ValueError("Content pack must be a JSON object")
    return data


def _archive_index(archive: ZipFile) -> dict[str, ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_ZIP_ENTRIES:
        raise ValueError("ZIP exceeds 2000 entries")
    if sum(entry.file_size for entry in entries) > MAX_UNCOMPRESSED_BYTES:
        raise ValueError("ZIP exceeds 60 MiB uncompressed")

    index: dict[str, ZipInfo] = {}
    for entry in entries:
        path = safe_relative_path(entry.orig_filename)
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if kind not in {0, stat.S_IFREG, stat.S_IFDIR}:
            raise ValueError("ZIP contains a symlink or special file")
        if path in index:
            raise ValueError("ZIP contains duplicate paths")
        if entry.flag_bits & 1 or entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
            raise ValueError("ZIP entries must be unencrypted and stored or deflated")
        index[path] = entry
    return index


def _manifest_prefix(index: dict[str, ZipInfo]) -> str:
    if "pack.json" in index and not index["pack.json"].is_dir():
        return ""
    folders = {path.split("/", 1)[0] for path in index}
    if len(folders) == 1:
        folder = next(iter(folders))
        prefix = f"{folder}/"
        entry = index.get(prefix + "pack.json")
        if entry and not entry.is_dir() and (folder not in index or index[folder].is_dir()):
            return prefix
    raise ValueError("Expected pack.json at the ZIP root or in one enclosing folder")


class _ArchiveMedia:
    def __init__(
        self, archive: ZipFile, index: dict[str, ZipInfo], prefix: str, staging: Path, destination: PurePosixPath,
    ) -> None:
        self.archive = archive
        self.index = index
        self.prefix = prefix
        self.staging = staging
        self.destination = destination
        self.files: dict[str, Path] = {}

    def reference(self, value: str) -> str:
        path = safe_relative_path(value)
        entry = self.index.get(self.prefix + path)
        if entry is None or entry.is_dir():
            raise ValueError("Referenced media is missing from the ZIP")
        if path not in self.files:
            self.files[path] = self.staging / f"media-{len(self.files)}"
        return str(self.destination / path)

    def stage_and_publish(self, data_dir: Path, undo: ExitStack) -> None:
        if not self.files:
            return
        size = sum(self.index[self.prefix + path].file_size for path in self.files)
        with media_write(data_dir, size):
            for path, staged in self.files.items():
                with self.archive.open(self.index[self.prefix + path]) as source, staged.open("xb") as destination:
                    shutil.copyfileobj(source, destination, length=64 * 1024)
            self.publish(data_dir, undo)

    def publish(self, data_dir: Path, undo: ExitStack) -> None:
        for index, (path, staged) in enumerate(self.files.items()):
            relative = PurePosixPath("media") / self.destination / path
            directory = data_dir
            for segment in relative.parts[:-1]:
                directory /= segment
                if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
                    raise ValueError("Unsafe media destination")
                if not directory.exists():
                    directory.mkdir()
                    undo.callback(directory.rmdir)
            target = directory / relative.name
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise ValueError("Unsafe media destination")
            if target.exists():
                backup = self.staging / f"backup-{index}"
                backup.hardlink_to(target)
                staged.replace(target)
                undo.callback(backup.replace, target)
            else:
                staged.replace(target)
                undo.callback(target.unlink)


def import_zip_pack(
    conn: sqlite3.Connection, file: BinaryIO, data_dir: Path, *, owner_user_id: int | None = None,
    keep_existing_words: bool = False,
) -> PackReport:
    with ZipFile(file) as archive:
        index = _archive_index(archive)
        prefix = _manifest_prefix(index)
        with archive.open(index[prefix + "pack.json"]) as manifest:
            data = read_pack(manifest)
        deck = data.get("deck")
        if not isinstance(deck, dict):
            raise ValueError("Content pack must contain a deck")
        deck_id = DECK_SLUG.validate_python(deck.get("id"))
        destination = (PurePosixPath("clips", deck_id) if owner_user_id is None else
                       PurePosixPath("private-clips", str(owner_user_id), deck_id))
        with capacity_errors(), TemporaryDirectory(prefix=".pack-", dir=data_dir) as staging, conn:
            conn.execute("BEGIN IMMEDIATE")
            media = _ArchiveMedia(archive, index, prefix, Path(staging), destination)
            report = import_pack_dict(conn, data, media.reference, owner_user_id=owner_user_id,
                                      keep_existing_words=keep_existing_words)
            with ExitStack() as undo:
                media.stage_and_publish(data_dir, undo)
                conn.commit()
                undo.pop_all()
            return report
