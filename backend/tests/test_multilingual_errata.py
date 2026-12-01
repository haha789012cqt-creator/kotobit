import json
import subprocess
import sys

from app.config import BACKEND_DIR, PROJECT_DIR
from app.db import connect
from app.packs import import_pack_dict


def run_errata(dbfile, *flags):
    proc = subprocess.run(
        [sys.executable, "-m", "app.correct_examples", "--round", "3", "--database", str(dbfile), *flags],
        cwd=BACKEND_DIR, text=True, capture_output=True, timeout=20,
    )
    assert proc.stdout, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def old_idiom():
    pack = json.loads((PROJECT_DIR / "packs/en_idioms_drama_pack.json").read_text())
    word = next(w for w in pack["words"] if w["text"] in {"give into", "give in to"})
    word["text"] = "give into"
    example = word["examples"][0]
    example["sentence"] = example["sentence"].replace("give in to the temptation", "give into the temptation")
    pack["words"] = [word]
    return pack


def test_rename_and_example_survive_retry_with_original_ids_and_review_state(client, settings):
    pack = old_idiom()
    with connect() as db:
        import_pack_dict(db, pack)
        user = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        word = dict(db.execute("SELECT * FROM words WHERE text='give into' AND owner_user_id IS NULL").fetchone())
        ex = dict(db.execute("SELECT * FROM examples WHERE word_id=?", (word["id"],)).fetchone())
        db.execute("UPDATE deck_words SET sort_order=127 WHERE word_id=?", (word["id"],))
        db.execute("INSERT INTO user_review_states(user_id,word_id,reps,stability,due_at) VALUES (?,?,9,17.5,'2027-01-01')",
                   (user, word["id"]))
        db.execute("INSERT INTO user_review_logs(user_id,word_id,rating,reviewed_at) VALUES (?,?,3,'2026-12-01')",
                   (user, word["id"]))
        review = dict(db.execute("SELECT * FROM user_review_states WHERE word_id=?", (word["id"],)).fetchone())
        logs = [dict(row) for row in db.execute("SELECT * FROM user_review_logs WHERE word_id=?", (word["id"],))]
    for flags, status in [([], "would_update"), (["--apply"], "updated"), (["--apply"], "already")]:
        code, report = run_errata(settings.db_path, *flags)
        assert code == 2  # Other public packages have not been installed in this fixture.
        result = next(row for row in report["rows"] if row.get("target") == "rename" and row["word"] == "give into")
        assert (result["status"], result["word_id"], result["example_id"]) == (status, word["id"], ex["id"])
        with connect() as db:
            expect_word = word | {"text": "give in to"} if flags else word
            expect_ex = ex | {"sentence": ex["sentence"].replace("give into", "give in to")} if flags else ex
            assert dict(db.execute("SELECT * FROM words WHERE id=?", (word["id"],)).fetchone()) == expect_word
            assert dict(db.execute("SELECT * FROM examples WHERE id=?", (ex["id"],)).fetchone()) == expect_ex
            assert db.execute("SELECT sort_order FROM deck_words WHERE deck_id=? AND word_id=?",
                              (pack["deck"]["id"], word["id"])).fetchone()[0] == 127
            assert dict(db.execute("SELECT * FROM user_review_states WHERE word_id=?", (word["id"],)).fetchone()) == review
            assert [dict(row) for row in db.execute("SELECT * FROM user_review_logs WHERE word_id=?", (word["id"],))] == logs
            if flags:
                assert db.execute("SELECT rowid FROM words_fts WHERE rowid=? AND words_fts MATCH ?",
                                  (word["id"], '"give in to"')).fetchone()
                assert not db.execute("SELECT rowid FROM words_fts WHERE rowid=? AND words_fts MATCH ?",
                                      (word["id"], '"give into"')).fetchone()


def test_rename_conflicts_and_manual_edits_never_partially_rewrite_the_example(client, settings):
    pack = old_idiom()
    with connect() as db:
        import_pack_dict(db, pack)
        word_id = db.execute("SELECT id FROM words WHERE owner_user_id IS NULL AND text='give into'").fetchone()[0]
        user_id = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        original = dict(db.execute("SELECT * FROM examples WHERE word_id=?", (word_id,)).fetchone())
        private = {**pack, "deck": {**pack["deck"], "id": "my-phrases"},
                   "words": [{**pack["words"][0], "text": "Give In To"}]}
        import_pack_dict(db, private, owner_user_id=user_id)
        private_id = db.execute("SELECT id FROM words WHERE owner_user_id=? AND text='Give In To'", (user_id,)).fetchone()[0]

    def check(reason):
        code, report = run_errata(settings.db_path, "--apply")
        item = next(r for r in report["rows"] if r.get("target") == "rename" and r["word"] == "give into")
        assert (code, item["status"], item["reason"]) == (2, "skipped", reason)
        with connect() as db:
            assert db.execute("SELECT text FROM words WHERE id=?", (word_id,)).fetchone()[0] == "give into"
            assert db.execute("SELECT sentence FROM examples WHERE id=?", (original["id"],)).fetchone()[0] == original["sentence"]

    check("name_conflict")  # Case-insensitive private destination, outside the curated deck.
    with connect() as db:
        assert db.execute("SELECT text FROM words WHERE id=?", (private_id,)).fetchone()[0] == "Give In To"
        db.execute("UPDATE words SET text='my own phrase' WHERE id=?", (private_id,))
        import_pack_dict(db, {**private, "deck": {**pack["deck"], "id": "other-public"}})
    check("name_conflict")  # Other public deck's destination is equally protected.
    with connect() as db:
        db.execute("UPDATE words SET text='other public spelling' WHERE text='Give In To' AND owner_user_id IS NULL")
        db.execute("INSERT INTO deck_words(deck_id,word_id) VALUES ('other-public',?)", (word_id,))
    check("shared_public_word")
    with connect() as db:
        db.execute("DELETE FROM deck_words WHERE deck_id='other-public' AND word_id=?", (word_id,))
        db.execute("UPDATE words SET notes='editor' WHERE id=?", (word_id,))
    check("mismatch")
    with connect() as db:
        db.execute("UPDATE words SET notes='' WHERE id=?", (word_id,))
        db.execute("UPDATE examples SET translation_zh='人工译文' WHERE id=?", (original["id"],))
    check("mismatch")
    with connect() as db:
        db.execute("INSERT INTO media_assets(id,created_at) VALUES ('recording','2026-12-01')")
        db.execute("UPDATE examples SET translation_zh=?,media_id='recording' WHERE id=?",
                   (original["translation_zh"], original["id"]))
    check("source_changed")
    with connect() as db:
        db.execute("UPDATE examples SET media_id=NULL WHERE id=?", (original["id"],))
        duplicate = {k: v for k, v in original.items() if k != "id"}
        duplicate["sentence"] = "Independently authored example."
        db.execute(f"INSERT INTO examples({','.join(duplicate)}) VALUES ({','.join('?' for _ in duplicate)})",
                   list(duplicate.values()))
    check("ambiguous")


def test_all_round_three_pack_updates_and_mixed_language_identity(client, settings):
    manifest = json.loads((BACKEND_DIR / "app/errata/english-jlpt-20261201-round3.json").read_text())
    packs = {}
    for file in [*PROJECT_DIR.glob("packs/en_*.json"), *PROJECT_DIR.glob("packs/ja_jlpt_*.json")]:
        pack = json.loads(file.read_text())
        packs[pack["deck"]["id"]] = pack

    for group in ("rows", "word_rows", "renames"):
        for patch in manifest[group]:
            word = packs[patch["deck_id"]]["words"][patch["word_number"] - 1]
            if group == "renames":
                assert word["text"] == patch["new_word"]
                word["text"] = patch["word"]
                anchor = patch["example"]
                assert word["examples"][0]["sentence"] == (anchor.get("sentence_after") or anchor["before"]["sentence"])
                word["examples"][0].update(anchor["before"])
            else:
                assert word["text"] == patch["word"]
                target = word["examples"][0] if group == "rows" else word
                assert {k: target[k] for k in patch["changes"]} == patch["changes"]
                target.update(patch["before"])
                for deck_id, snapshot in patch.get("alternate_sources", {}).items():
                    alternate = next(w for w in packs[deck_id]["words"] if w["text"] == patch["word"])
                    assert {k: alternate[k] for k in patch["changes"]} == patch["changes"]
                    alternate.update(snapshot)

    with connect() as db:
        # The shared English words now originate from IELTS, not the advanced spoken deck.
        for key in sorted(packs, reverse=True):
            import_pack_dict(db, packs[key], keep_existing_words=True)
        ja = {"schema": "kotobit-pack-v1", "deck": {"id": "other-language", "name": "JA", "lang": "ja"},
              "words": [{"lang": "ja", "text": "give in to", "meaning_zh": "和製英語の調査資料"}]}
        import_pack_dict(db, ja)
        jp_word = dict(db.execute("SELECT * FROM words WHERE lang='ja' AND text='give in to'").fetchone())
        # A private duplicate of the source and a private bookmark of the public ID are distinct.
        admin = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        private = old_idiom()
        private["deck"]["id"] = "saved-phrases"
        import_pack_dict(db, private, owner_user_id=admin)
        own = dict(db.execute("SELECT * FROM words WHERE owner_user_id=? AND text='give into'", (admin,)).fetchone())
        public_id = db.execute("SELECT id FROM words WHERE owner_user_id IS NULL AND lang='en' AND text='give into'").fetchone()[0]
        db.execute("INSERT INTO deck_words(deck_id,word_id,sort_order) VALUES ('saved-phrases',?,4)", (public_id,))
        db.execute("""CREATE TRIGGER stop_rename BEFORE UPDATE OF sentence ON examples
                      WHEN old.sentence LIKE '%give into the temptation%'
                      BEGIN SELECT RAISE(ABORT, 'paired update interrupted'); END""")

    before = run_errata(settings.db_path)[1]
    total = len(manifest["rows"]) + len(manifest["word_rows"]) + len(manifest["renames"])
    assert before["counts"] == {"would_update": total}
    proc = subprocess.run(
        [sys.executable, "-m", "app.correct_examples", "--round", "3", "--apply", "--database", str(settings.db_path)],
        cwd=BACKEND_DIR, text=True, capture_output=True, timeout=20,
    )
    assert proc.returncode == 1 and "paired update interrupted" in proc.stderr
    assert run_errata(settings.db_path)[1] == before
    with connect() as db:
        db.execute("DROP TRIGGER stop_rename")

    for expected in ("updated", "already"):
        code, report = run_errata(settings.db_path, "--apply")
        assert code == 0 and report["counts"] == {expected: total}
    with connect() as db:
        assert dict(db.execute("SELECT * FROM words WHERE id=?", (own["id"],)).fetchone()) == own
        assert dict(db.execute("SELECT * FROM words WHERE id=?", (jp_word["id"],)).fetchone()) == jp_word
        assert db.execute("SELECT sort_order FROM deck_words WHERE deck_id='saved-phrases' AND word_id=?",
                          (public_id,)).fetchone()[0] == 4
        assert db.execute("SELECT text FROM words WHERE id=?", (public_id,)).fetchone()[0] == "give in to"


def test_existing_destination_in_same_deck_and_private_source_cannot_be_renamed(client, settings):
    pack = old_idiom()
    with connect() as db:
        import_pack_dict(db, pack)
        target = {**pack, "words": [{**pack["words"][0], "text": "give in to"}]}
        import_pack_dict(db, target)
        user = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        private = {**pack, "deck": {**pack["deck"], "id": "private-source-check"}}
        import_pack_dict(db, private, owner_user_id=user)
        private_id = db.execute("SELECT id FROM words WHERE owner_user_id=? AND text='give into'", (user,)).fetchone()[0]
        db.execute("INSERT INTO deck_words(deck_id,word_id) VALUES (?,?)", (pack["deck"]["id"], private_id))
    code, report = run_errata(settings.db_path, "--apply")
    conflict = next(row for row in report["rows"] if row.get("target") == "rename" and row["word"] == "give into")
    assert code == 2 and conflict["reason"] == "name_conflict"
    with connect() as db:
        assert db.execute("SELECT count(*) FROM words WHERE lang='en' AND text IN ('give into','give in to')").fetchone()[0] == 3
        db.execute("""DELETE FROM deck_words WHERE deck_id=? AND word_id IN
            (SELECT id FROM words WHERE owner_user_id IS NULL AND text IN ('give into','give in to'))""", (pack["deck"]["id"],))
    code, report = run_errata(settings.db_path, "--apply")
    no_public = next(row for row in report["rows"] if row.get("target") == "rename" and row["word"] == "give into")
    assert code == 2 and no_public["reason"] == "not_found"
    with connect() as db:
        assert db.execute("SELECT text FROM words WHERE id=?", (private_id,)).fetchone()[0] == "give into"
