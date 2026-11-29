"""Import public Kotobit JSON packs from the command line."""

import argparse
import json
import sqlite3
from pathlib import Path
from time import perf_counter

from .db import connect, init_db
from .packs import import_pack_dict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import kotobit-pack-v1 JSON packs as public packs.")
    parser.add_argument("packs", metavar="PACK.json", type=Path, nargs="+")
    args = parser.parse_args(argv)

    start = perf_counter()
    init_db()
    with connect() as conn:
        for path in args.packs:
            try:
                report = import_pack_dict(conn, json.loads(path.read_text(encoding="utf-8")), owner_user_id=None)
            except (OSError, ValueError, sqlite3.Error) as exc:
                parser.exit(1, f"{path}: {exc}\n")
            print(f"{report['deck_id']}: {report['words_upserted']} words, {report['examples_upserted']} examples")
    print(f"Total: {len(args.packs)} packs in {perf_counter() - start:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
