import hashlib
import json
import lzma
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def test_install_checks_artifact_and_keeps_a_working_dictionary_on_failure(tmp_path):
    original = tmp_path / 'prepared.sqlite3'
    with sqlite3.connect(original) as db:
        db.executescript("""CREATE TABLE entries(id INTEGER PRIMARY KEY,lang,headword,reading,reading_key,senses_json);
          CREATE TABLE forms(lang,form,entry_id,rank); CREATE TABLE metadata(key,value);
          INSERT INTO entries VALUES(1,'ja','駅','えき','えき','[]');
          INSERT INTO forms VALUES('ja','駅',1,0); INSERT INTO metadata VALUES('source_type','zhwiktionary');
          PRAGMA user_version=1;""")
    archive=tmp_path/'index.xz'
    payload=original.read_bytes()
    archive.write_bytes(lzma.compress(payload))
    spec={"id":"zhwiktionary","archive":archive.name,"archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),
          "sqlite_sha256":hashlib.sha256(payload).hexdigest(),"sqlite_bytes":len(payload)}
    manifest=tmp_path/'manifest.json'
    def install(reserve=0):
        manifest.write_text(json.dumps({"format":"kotobit-dictionaries-v1","dictionaries":[spec]}))
        return subprocess.run([sys.executable,"-m","app.install_dictionary",str(manifest)],capture_output=True,text=True,
                              env={**os.environ,"DATA_DIR":str(tmp_path/'data'),"MEDIA_MIN_FREE_BYTES":str(reserve)},cwd=Path(__file__).parents[1])
    result=install()
    assert result.returncode==0,result.stderr
    target=tmp_path/'data/dictionaries/zhwiktionary.sqlite3'
    assert target.read_bytes()==payload
    inode=target.stat().st_ino
    assert install(reserve=10**18).returncode==0 and target.stat().st_ino==inode
    spec["sqlite_sha256"]="a"*64
    assert install().returncode!=0 and target.read_bytes()==payload and target.stat().st_ino==inode
    assert install(reserve=10**18).returncode!=0 and target.stat().st_ino==inode
    spec["archive"]="../index.xz"
    assert install().returncode!=0 and target.read_bytes()==payload


def test_distributed_dictionary_archives_match_the_manifest():
    root=Path(__file__).parents[2] / "packs/dictionaries"
    release=json.loads((root/"manifest.json").read_text())
    assert {entry["id"] for entry in release["dictionaries"]}=={"ecdict","zhwiktionary"}
    for entry in release["dictionaries"]:
        archive=root/entry["archive"]
        assert archive.stat().st_size==entry["archive_bytes"]
        with archive.open("rb") as data:
            assert hashlib.file_digest(data,"sha256").hexdigest()==entry["archive_sha256"]
