import json
import subprocess
import sys

import pytest

from app.config import BACKEND_DIR, PROJECT_DIR
from app.db import connect
from app.packs import import_pack_dict


PATCH = BACKEND_DIR / "app/errata/anime-examples-20261201.json"
PACKS = {"anime-frieren-s1":"anime_frieren_pack.json", "anime-kusuriya":"anime_kusuriya_pack.json",
         "anime-seitokai-ana":"anime_seitokai_ana_pack.json"}


def run_cli(db, *args):
    run = subprocess.run([sys.executable, "-m", "app.correct_examples", "--database", str(db), *args],
                         cwd=BACKEND_DIR, text=True, capture_output=True, timeout=15)
    return run.returncode, json.loads(run.stdout) if run.stdout else run.stderr


@pytest.fixture
def legacy(client, settings):
    assert PATCH.is_file(), "An auditable patch must ship with the runtime"
    changes = json.loads(PATCH.read_text())["rows"]
    packs = {key: json.loads((PROJECT_DIR / "packs" / name).read_text()) for key, name in PACKS.items()}
    for row in changes:
        w = packs[row["deck_id"]]["words"][row["word_number"] - 1]
        assert w["text"] == row["word"]
        example = w["examples"][0]
        assert {k:example[k] for k in row["changes"]} == row["changes"]
        example.update(row["before"])
    with connect() as db:
        for pack in packs.values():
            import_pack_dict(db, pack, keep_existing_words=True)
    return settings.db_path, changes


def test_source_packs_ship_only_listed_corrections_and_cli_updates_legacy_ids(legacy):
    dbfile, rows = legacy
    assert len(rows) == 62 and sum(len(row["changes"]) for row in rows) == 64
    with connect() as db:
        original = {e["id"]: dict(e) for e in db.execute("SELECT * FROM examples")}
    code, dry = run_cli(dbfile, "--dry-run")
    assert code == 0 and dry["counts"]["would_update"] == 62
    with connect() as db:
        assert {e["id"]:dict(e) for e in db.execute("SELECT * FROM examples")} == original
    code, applied = run_cli(dbfile, "--apply")
    assert code == 0 and applied["counts"]["updated"] == 62
    expected = {i:dict(value) for i,value in original.items()}
    for patch, item in zip(rows, applied["rows"], strict=True):
        assert (patch["word"],patch["deck_id"]) == (item["word"],item["deck_id"])
        assert {k:original[item["example_id"]][k] for k in patch["before"]} == patch["before"]
        expected[item["example_id"]].update(patch["changes"])
    with connect() as db:
        assert {e["id"]:dict(e) for e in db.execute("SELECT * FROM examples")} == expected
        camp = next(i["example_id"] for i in applied["rows"] if i["word"]=="野営")
        assert db.execute("SELECT rowid FROM examples_fts WHERE examples_fts MATCH ? AND rowid=?", ('"フリーレン様"',camp)).fetchone()
    for mode in ([], ["--apply"]):
        code, result = run_cli(dbfile, *mode)
        assert code == 0 and result["counts"]["already"] == 62


def test_drift_private_copies_shared_public_words_and_ambiguous_pairs(legacy):
    dbfile, rows = legacy
    selected = {r["word"]:r for r in rows}
    camp = selected["野営"]
    with connect() as db:
        def example_for(text):
            return db.execute("""SELECT e.* FROM examples e JOIN words w ON w.id=e.word_id
                WHERE w.text=? AND w.owner_user_id IS NULL AND e.source_title=?""", (text,selected[text]["source_title"])).fetchone()
        old = example_for("野営")
        other = {"schema":"kotobit-pack-v1","deck":{"id":"other-work","name":"Other","lang":"ja","category":"anime"},
                 "words":[{"text":"野営","lang":"ja","meaning_zh":"营地（自定义）","examples":[
                     {"source_type":"anime","source_title":"其他作品","sentence":"別の野営。","translation_zh":"另一处营地。"}]}]}
        import_pack_dict(db, other, keep_existing_words=True)
        admin = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        other["deck"]["id"]="my-private-camp"
        other["words"][0]["examples"][0].update(**camp["before"],source_title=camp["source_title"],source_meta=camp["source_meta"])
        import_pack_dict(db, other, owner_user_id=admin)
        # Even a legacy mistaken link from a public deck into a private copy cannot select that word.
        private_word = db.execute("SELECT id FROM words WHERE owner_user_id=? AND text='野営'", (admin,)).fetchone()[0]
        db.execute("INSERT INTO deck_words(deck_id,word_id) VALUES (?,?)", (camp["deck_id"],private_word))
        db.execute("UPDATE words SET notes='我的现场批注', meaning_zh='现场释义' WHERE id=?", (old["word_id"],))
        db.execute("UPDATE examples SET translation_zh='人工重译' WHERE id=?", (example_for("対象")["id"],))
        db.execute("UPDATE examples SET source_meta_json='{}' WHERE id=?", (example_for("細工")["id"],))
        db.execute("UPDATE examples SET reading_sentence='现场补的读音' WHERE id=?", (example_for("灯火")["id"],))
        ex=example_for("篝火")
        dup=dict(ex); del dup["id"]
        dup["sentence"]=selected["篝火"]["changes"]["sentence"]
        db.execute(f"INSERT INTO examples({','.join(dup)}) VALUES ({','.join('?' for _ in dup)})",tuple(dup.values()))
        # Rows still exist, but the keyed example no longer belongs to the audited public deck.
        db.execute("DELETE FROM deck_words WHERE deck_id=? AND word_id=?", ("anime-seitokai-ana",example_for("受付")["word_id"]))
        total = db.execute("SELECT count(*) FROM examples").fetchone()[0]
    code, report = run_cli(dbfile, "--apply")
    skipped={i["word"]:i["reason"] for i in report["rows"] if i["status"]=="skipped"}
    assert code == 2 and report["counts"]["updated"] == 57
    assert set(skipped) == {"対象","細工","灯火","篝火","受付"} and skipped["篝火"]=="ambiguous"
    with connect() as db:
        assert example_for("対象")["sentence"] == selected["対象"]["before"]["sentence"]
        assert example_for("対象")["translation_zh"] == "人工重译"
        assert db.execute("SELECT count(*) FROM examples").fetchone()[0] == total
        assert db.execute("SELECT sentence FROM examples WHERE id=?",(old["id"],)).fetchone()[0] == camp["changes"]["sentence"]
        assert db.execute("""SELECT e.sentence FROM examples e JOIN words w ON w.id=e.word_id
            WHERE w.owner_user_id IS NOT NULL AND w.text='野営'""").fetchone()[0] == camp["before"]["sentence"]
        assert db.execute("SELECT sentence FROM examples WHERE source_title='其他作品'").fetchone()[0] == "別の野営。"
        assert tuple(db.execute("SELECT notes,meaning_zh FROM words WHERE id=?", (old["word_id"],)).fetchone()) == ("我的现场批注","现场释义")


def test_database_error_rolls_back_preceding_edits_and_dry_run_does_not_create_database(legacy, tmp_path):
    dbfile, rows = legacy
    with connect() as db:
        db.execute("""CREATE TRIGGER fail_patch BEFORE UPDATE ON examples WHEN new.source_title=old.source_title
                      AND old.word_id=(SELECT id FROM words WHERE text='篝火' AND owner_user_id IS NULL)
                      BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    code, _ = run_cli(dbfile, "--apply")
    assert code == 1
    code, report = run_cli(dbfile, "--dry-run")
    assert code == 0 and report["counts"]["would_update"] == 62
    missing = tmp_path / "no-database.db"
    assert run_cli(missing)[0] == 1 and not missing.exists()

def test_private_deck_and_example_with_attached_media_are_skipped(legacy):
    dbfile, _ = legacy
    with connect() as db:
        admin = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        db.execute("UPDATE decks SET owner_user_id=? WHERE id='anime-seitokai-ana'", (admin,))
        db.execute("INSERT INTO media_assets(id,created_at) VALUES ('operator-audio','2026-12-01')")
        db.execute("""UPDATE examples SET media_id='operator-audio'
                      WHERE word_id=(SELECT id FROM words WHERE text='暖を取る' AND owner_user_id IS NULL)""")
    code, report = run_cli(dbfile, "--apply")
    skipped = {row["word"]:row["reason"] for row in report["rows"] if row["status"]=="skipped"}
    assert code == 2 and skipped == {"受付":"not_found", "サポート":"not_found", "暖を取る":"source_changed"}


def test_partially_applied_known_pair_only_updates_the_remaining_field(legacy):
    dbfile, rows = legacy
    patch = next(r for r in rows if r["word"] == "叙任")
    with connect() as db:
        db.execute("""UPDATE examples SET sentence=?, external_key=NULL
                      WHERE source_title=? AND sentence=?""",
                   (patch["changes"]["sentence"], patch["source_title"], patch["before"]["sentence"]))
    code, report = run_cli(dbfile, "--apply")
    matching = next(r for r in report["rows"] if r["word"] == "叙任")
    assert code == 0 and matching["fields"] == ["translation_zh"]
    with connect() as db:
        row = db.execute("SELECT sentence,translation_zh,external_key FROM examples WHERE id=?", (matching["example_id"],)).fetchone()
        assert tuple(row) == (patch["changes"]["sentence"], patch["changes"]["translation_zh"], None)
