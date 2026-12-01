"""Import public Kotobit content packs from the command line."""

import argparse
import sqlite3
import zlib
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile

from .config import get_settings
from .db import connect, init_db
from .pack_archive import import_zip_pack, read_pack
from .packs import import_pack_dict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import kotobit-pack-v1 JSON or ZIP packs as public packs.")
    parser.add_argument("packs", metavar="PACK", type=Path, nargs="+")
    parser.add_argument("--keep-existing-words", action="store_true",
                        help="Preserve existing public word fields while adding deck membership and examples.")
    args = parser.parse_args(argv)

    start = perf_counter()
    init_db()
    with connect() as conn:
        for path in args.packs:
            try:
                with path.open("rb") as file:
                    if path.suffix.lower() == ".zip":
                        report = import_zip_pack(conn, file, get_settings().DATA_DIR,
                                                 keep_existing_words=args.keep_existing_words)
                    else:
                        report = import_pack_dict(conn, read_pack(file), keep_existing_words=args.keep_existing_words)
            except (OSError, ValueError, sqlite3.Error, BadZipFile, EOFError, NotImplementedError, zlib.error) as exc:
                parser.exit(1, f"{path}: {exc}\n")
            print(f"{report['deck_id']}: {report['words_upserted']} words, {report['examples_upserted']} examples")
    print(f"Total: {len(args.packs)} packs in {perf_counter() - start:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
