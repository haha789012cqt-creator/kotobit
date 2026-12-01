"""Import public Kotobit content packs from the command line."""

import argparse
import json
import sqlite3
import zlib
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile

from .config import get_settings
from .db import connect, init_db, utc_timestamp
from .pack_archive import import_zip_pack, read_pack
from .packs import Pack, import_pack_dict


def update_official_videos(conn: sqlite3.Connection, pack: Pack) -> None:
    videos = pack.deck.meta.get("official_videos")
    if not isinstance(videos, list) or any(not isinstance(video, dict) for video in videos):
        raise ValueError("Expected deck.meta.official_videos to contain a list of videos")
    with conn:
        updated = conn.execute(
            """UPDATE decks SET meta_json = json_set(meta_json, '$.official_videos', json(?)), updated_at = ?
               WHERE id = ? AND owner_user_id IS NULL""",
            (json.dumps(videos, ensure_ascii=False), utc_timestamp(), pack.deck.id),
        )
        if not updated.rowcount:
            raise ValueError(f"Public deck not found: {pack.deck.id}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import kotobit-pack-v1 JSON or ZIP packs as public packs.")
    parser.add_argument("packs", metavar="PACK", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--update-official-videos", action="store_true",
                      help="Update only the official video list of an existing public deck, from a JSON pack.")
    mode.add_argument("--keep-existing-words", action="store_true",
                        help="Preserve existing public word fields while adding deck membership and examples.")
    args = parser.parse_args(argv)

    start = perf_counter()
    init_db()
    with connect() as conn:
        for path in args.packs:
            try:
                with path.open("rb") as file:
                    if args.update_official_videos:
                        if path.suffix.lower() != ".json":
                            raise ValueError("--update-official-videos expects a JSON pack")
                        pack = Pack.model_validate(read_pack(file))
                        update_official_videos(conn, pack)
                        print(f"{pack.deck.id}: updated official videos")
                        continue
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
