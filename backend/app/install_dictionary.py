"""Install checked read-only dictionary indexes from a local release manifest."""
import argparse
import hashlib
import lzma
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from .config import get_settings
from .media_storage import media_write

Source = Literal["ecdict", "zhwiktionary"]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class DictionaryArtifact(BaseModel):
    id: Source
    archive: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.xz$")]
    archive_sha256: Digest
    sqlite_sha256: Digest
    sqlite_bytes: int = Field(strict=True, gt=0)


class Release(BaseModel):
    format: Literal["kotobit-dictionaries-v1"]
    dictionaries: list[DictionaryArtifact] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_sources(self) -> Self:
        if len({entry.id for entry in self.dictionaries}) != len(self.dictionaries):
            raise ValueError("Dictionary source is listed more than once")
        return self


def _verify_index(path: Path, source: str) -> None:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA user_version").fetchone() != (1,) or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid dictionary schema version or SQLite integrity check")
        if db.execute("SELECT value FROM metadata WHERE key='source_type'").fetchone() != (source,):
            raise ValueError("Index belongs to a different dictionary source")
        if not db.execute("""SELECT e.lang,e.headword,e.reading,e.reading_key,e.senses_json FROM forms f
                          JOIN entries e ON e.id=f.entry_id WHERE f.rank=0 LIMIT 1""").fetchone():
            raise ValueError("Index contains no usable headwords")


def install(artifact: DictionaryArtifact, bundle: Path, data_dir: Path) -> str:
    folder = data_dir / "dictionaries"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{artifact.id}.sqlite3"
    if target.is_file() and target.stat().st_size == artifact.sqlite_bytes:
        with target.open("rb") as existing:
            if hashlib.file_digest(existing, "sha256").hexdigest() == artifact.sqlite_sha256:
                return "already installed"
    with (bundle / artifact.archive).open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != artifact.archive_sha256:
            raise ValueError(f"{artifact.archive}: archive checksum mismatch")
        archive.seek(0)
        with TemporaryDirectory(prefix=".install-", dir=folder) as staging:
            staged = Path(staging) / target.name
            written = 0
            digest = hashlib.sha256()
            with media_write(data_dir, artifact.sqlite_bytes):
                with lzma.open(archive, "rb") as source, staged.open("xb") as output:
                    while chunk := source.read(1024**2):
                        written += len(chunk)
                        if written > artifact.sqlite_bytes:
                            raise ValueError("Decompressed dictionary exceeds its declared size")
                        digest.update(chunk)
                        output.write(chunk)
                if written != artifact.sqlite_bytes or digest.hexdigest() != artifact.sqlite_sha256:
                    raise ValueError("Decompressed dictionary checksum or size mismatch")
                _verify_index(staged, artifact.id)
            staged.replace(target)
    return "installed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--only", choices=("ecdict","zhwiktionary"))
    args = parser.parse_args(argv)
    try:
        release = Release.model_validate_json(args.manifest.read_bytes())
        entries = [item for item in release.dictionaries if args.only is None or item.id == args.only]
        if not entries:
            raise ValueError("Requested source is absent from this release")
        for artifact in entries:
            result = install(artifact, args.manifest.parent, get_settings().DATA_DIR)
            print(f"{artifact.id}: {result}")
    except (OSError, ValueError, sqlite3.Error, lzma.LZMAError, EOFError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
