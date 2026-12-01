import json
import subprocess
import sys

from app.config import BACKEND_DIR, PROJECT_DIR
from app.db import connect
from app.packs import import_pack_dict


def run_round_two(db_path, *flags):
    process = subprocess.run(
        [sys.executable, "-m", "app.correct_examples", "--round", "2", "--database", str(db_path), *flags],
        cwd=BACKEND_DIR, text=True, capture_output=True, timeout=15,
    )
    assert process.stdout, process.stderr
    return process.returncode, json.loads(process.stdout)


def test_round_two_previews_public_pronunciation_without_touching_learner_state(client, settings):
    pack = json.loads((PROJECT_DIR / "packs/anime_korekaite_pack.json").read_text())
    word = next(w for w in pack["words"] if w["text"] == "感情移入")
    word["reading"] = "かんじょうにゅう"
    pack["words"] = [word]
    with connect() as db:
        import_pack_dict(db, pack, keep_existing_words=True)
        word_id = db.execute(
            "SELECT id FROM words WHERE owner_user_id IS NULL AND text='感情移入'"
        ).fetchone()[0]
        user_id = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        db.execute("""INSERT INTO user_review_states(user_id,word_id,reps,stability,due_at)
                      VALUES (?,?,17,12.4,'2026-12-19')""", (user_id, word_id))
        db.execute("UPDATE words SET mnemonic_json=? WHERE id=?", ('{"note":"cached"}', word_id))
        original = dict(db.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone())
        original_review = dict(db.execute("SELECT * FROM user_review_states WHERE word_id=?", (word_id,)).fetchone())

    for flags, status in [([], "would_update"), (["--apply"], "updated"), (["--apply"], "already")]:
        code, report = run_round_two(settings.db_path, *flags)
        assert code == 2  # Only one of the reviewed words was installed.
        row = next(row for row in report["rows"] if row.get("word_id") == word_id)
        assert row["status"] == status
        expected = original if not flags else original | {"reading": "かんじょういにゅう"}
        with connect() as db:
            assert dict(db.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()) == expected
            assert dict(db.execute("SELECT * FROM user_review_states WHERE word_id=?", (word_id,)).fetchone()) == original_review


def test_corrections_check_both_owners_membership_and_prior_editorial_fields(client, settings):
    pack = json.loads((PROJECT_DIR / "packs/anime_korekaite_pack.json").read_text())
    changes = {"島育ち": "しまうち", "語り口": "かたりぐち", "合評": "ごうひょう", "根詰める": "ねづめる"}
    pack["words"] = [w for w in pack["words"] if w["text"] in changes]
    for word in pack["words"]:
        word["reading"] = changes[word["text"]]
        word["examples"] = []
    # The reading is still old, but the other half of this two-field correction is already new.
    assert pack["words"][0]["text"] == "根詰める"
    with connect() as db:
        import_pack_dict(db, pack, keep_existing_words=True)
        user_id = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        private_pack = {**pack, "deck": {**pack["deck"], "id": "my-edited-words"}}
        import_pack_dict(db, private_pack, owner_user_id=user_id)
        private_id = db.execute("SELECT id FROM words WHERE owner_user_id=? AND text='島育ち'", (user_id,)).fetchone()[0]
        db.execute("DELETE FROM deck_words WHERE deck_id=? AND word_id=(SELECT id FROM words WHERE "
                   "owner_user_id IS NULL AND text='島育ち')", (pack["deck"]["id"],))
        db.execute("INSERT INTO deck_words(deck_id,word_id) VALUES (?,?)", (pack["deck"]["id"], private_id))
        db.execute("UPDATE words SET notes='自己加的笔记' WHERE owner_user_id IS NULL AND text='語り口'")
        db.execute("UPDATE words SET meaning_zh='自己编写的释义' WHERE owner_user_id IS NULL AND text='合評'")
        before = [tuple(row) for row in db.execute("SELECT * FROM words ORDER BY id")]

    code, report = run_round_two(settings.db_path, "--apply")
    skipped = {r["word"]: r.get("reason") for r in report["rows"] if r.get("target") == "word"}
    assert code == 2
    assert {w: skipped[w] for w in changes} == {
        "島育ち": "not_found", "語り口": "mismatch", "合評": "mismatch", "根詰める": "mismatch",
    }
    with connect() as db:
        assert [tuple(row) for row in db.execute("SELECT * FROM words ORDER BY id")] == before
        # The word itself is public, but the deck was reassigned to a private owner.
        db.execute("UPDATE decks SET owner_user_id=? WHERE id=?", (user_id, pack["deck"]["id"]))
    code, report = run_round_two(settings.db_path, "--apply")
    assert code == 2
    assert all(r["reason"] == "not_found" for r in report["rows"] if r.get("target") == "word")


def test_second_manifest_matches_source_packs_and_rolls_back_both_kinds(client, settings):
    manifest = json.loads((BACKEND_DIR / "app/errata/anime-content-20261201-round2.json").read_text())
    packs = {}
    for filename in (PROJECT_DIR / "packs").glob("anime_*.json"):
        pack = json.loads(filename.read_text())
        packs[pack["deck"]["id"]] = pack
    for kind, corrections in [("example", manifest["rows"]), ("word", manifest["word_rows"])]:
        for row in corrections:
            word = packs[row["deck_id"]]["words"][row["word_number"] - 1]
            assert word["text"] == row["word"]
            target = word if kind == "word" else word["examples"][0]
            assert {field: target[field] for field in row["changes"]} == row["changes"]
            target.update(row["before"])
    with connect() as db:
        for pack in packs.values():
            import_pack_dict(db, pack, keep_existing_words=True)
        original_words = [tuple(row) for row in db.execute("SELECT * FROM words ORDER BY id")]
        original_examples = [tuple(row) for row in db.execute("SELECT * FROM examples ORDER BY id")]
        db.execute("""CREATE TRIGGER stop_errata BEFORE UPDATE ON words WHEN old.text='荷運び'
                      BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    failed = subprocess.run(
        [sys.executable, "-m", "app.correct_examples", "--round", "2", "--apply", "--database", str(settings.db_path)],
        cwd=BACKEND_DIR, text=True, capture_output=True, timeout=15,
    )
    assert failed.returncode == 1 and "interrupted" in failed.stderr
    with connect() as db:
        assert [tuple(row) for row in db.execute("SELECT * FROM words ORDER BY id")] == original_words
        assert [tuple(row) for row in db.execute("SELECT * FROM examples ORDER BY id")] == original_examples
        db.execute("DROP TRIGGER stop_errata")
    total = len(manifest["rows"]) + len(manifest["word_rows"])
    for flags, status in [(["--dry-run"], "would_update"), (["--apply"], "updated"), (["--apply"], "already")]:
        code, report = run_round_two(settings.db_path, *flags)
        assert code == 0 and report["counts"] == {status: total}
