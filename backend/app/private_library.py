"""One owner-only edition stored outside the public media tree. Activation is CLI-only."""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Self

from filelock import FileLock
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .auth import User
from .config import Settings, get_settings
from .db import connect
from .media_storage import media_write
from .schemas import ShortText, Slug

Asset = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Window(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    words: list[ShortText] = Field(min_length=1)


class Episode(BaseModel):
    number: int = Field(gt=0)
    title: ShortText
    asset: Asset
    creator: ShortText
    source: Annotated[
        str, StringConstraints(pattern=r"^https://www\.bilibili\.com/video/BV[a-zA-Z0-9]{10}/\?p=[1-9][0-9]*$")
    ]
    size: int = Field(gt=0)
    duration_ms: int = Field(gt=0)
    cues: list[Window]

    @model_validator(mode="after")
    def valid_windows(self) -> Self:
        last_end = 0
        for cue in self.cues:
            if not last_end <= cue.start_ms < cue.end_ms <= self.duration_ms:
                raise ValueError("Invalid cue window")
            last_end = cue.end_ms
        return self


class Collection(BaseModel):
    deck_id: Slug
    title: ShortText
    episodes: list[Episode] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def valid_order(self) -> Self:
        if [e.number for e in self.episodes] != list(range(1, len(self.episodes) + 1)):
            raise ValueError("Episode numbers must be contiguous")
        if len({e.asset for e in self.episodes}) != len(self.episodes):
            raise ValueError("Duplicate video")
        return self


def owner_id(db: sqlite3.Connection, settings: Settings) -> int | None:
    if not settings.ADMIN_PHONE.strip():
        return None
    row = db.execute(
        "SELECT id FROM users WHERE role_id='admin' AND is_active=1 AND phone=?",
        (settings.ADMIN_PHONE.strip(),),
    ).fetchone()
    return row[0] if row else None


def current(settings: Settings) -> dict:
    path = settings.DATA_DIR / "rotation" / "current.json"
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return {"revision": "", "episodes": []}
    raw = json.loads(content)
    return dict(
        Collection.model_validate(raw).model_dump(),
        owner_id=raw["owner_id"],
        revision=hashlib.sha256(content).hexdigest(),
    )


def available(db: sqlite3.Connection, user: User) -> dict | None:
    if not user.can_admin:
        return None
    settings = get_settings()
    if user.id != owner_id(db, settings):
        return None
    try:
        index = current(settings)
    except (KeyError, TypeError, ValueError, OSError):
        # A damaged optional library must not break the owner's entire vocabulary catalog.
        return None
    if user.id != index.get("owner_id"):
        return None
    index.pop("owner_id")
    return index


def indexed_words(edition: dict) -> list[str]:
    return list(
        dict.fromkeys(
            word for episode in edition["episodes"] for cue in episode["cues"] for word in cue["words"]
        )
    )


def video_path(settings: Settings, asset: str) -> Path:
    return settings.DATA_DIR / "rotation" / "objects" / (asset + ".mp4")


def activate(settings: Settings, payload: dict) -> str:
    edition = Collection.model_validate(payload)
    folder = settings.DATA_DIR / "rotation"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with FileLock(folder / ".switch.lock"):
        previous = current(settings)
        if payload["previous"] != previous["revision"]:
            raise ValueError("The active edition has changed. Reload its manifest before replacing it.")
        with connect() as db:
            owner = owner_id(db, settings)
            if owner is None or owner != previous.get("owner_id", owner):
                raise ValueError("Missing or changed library owner")
            words = {
                r[0]
                for r in db.execute(
                    """SELECT w.text FROM deck_words dw JOIN words w ON dw.word_id=w.id
                JOIN decks d ON d.id=dw.deck_id WHERE dw.deck_id=? AND d.owner_user_id IS NULL
                AND d.category='anime' AND w.lang='ja' AND w.owner_user_id IS NULL""",
                    (edition.deck_id,),
                )
            }
        if not words:
            raise ValueError("Missing public anime deck")
        for ep in edition.episodes:
            if any(not set(line.words) <= words for line in ep.cues):
                raise ValueError("Unknown word in cue")
            path = video_path(settings, ep.asset)
            if path.is_symlink() or not path.is_file() or path.stat().st_size != ep.size:
                raise ValueError(f"Missing or incomplete episode {ep.number}")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != ep.asset:
                    raise ValueError(f"Checksum mismatch in episode {ep.number}")
        content = json.dumps(dict(edition.model_dump(), owner_id=owner), ensure_ascii=False).encode()
        with media_write(settings.DATA_DIR, len(content)):
            fd, name = tempfile.mkstemp(dir=folder)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, folder / "current.json")
            finally:
                Path(name).unlink(missing_ok=True)
        # Retire only objects in the previous index. Unrelated files, uploads in
        # flight, old local masters and media/series are outside this operation.
        active = {e.asset for e in edition.episodes}
        for old in previous["episodes"]:
            if old["asset"] not in active:
                video_path(settings, old["asset"]).unlink(missing_ok=True)
    return hashlib.sha256(content).hexdigest()


if __name__ == "__main__":
    if sys.argv[1:] == ["current"]:
        index = current(get_settings())
        print(
            json.dumps(
                {"revision": index["revision"], "episodes": [{"asset": e["asset"]} for e in index["episodes"]]}
            )
        )
    elif sys.argv[1:] == ["activate"]:
        print("Activated", activate(get_settings(), json.load(sys.stdin)))
    else:
        raise SystemExit("Use current or activate")
