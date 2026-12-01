import gzip
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/build_lookup_dictionary.py"


def build(source, output):
    return subprocess.run([sys.executable, str(SCRIPT), str(source), str(output),
                           "--snapshot", "2026-11-01"], capture_output=True, text=True)


def test_dictionary_build_keeps_chinese_glosses_homographs_and_explicit_inflections(tmp_path):
    source, out = tmp_path / "raw.gz", tmp_path / "dictionary.sqlite3"
    rows = [
        {"lang_code":"ja","word":"取り扱う","pos_title":"動詞","forms":[
            {"form":"取り扱う","tags":["canonical"],"ruby":[["取","と"],["扱","あつか"]]},
            {"form":"取り扱った","tags":["past"]}],
         "senses":[{"glosses":["經手，辦理"],"examples":[{"text":"只做釋義，不應收錄這個例句"}]}]},
        *[{"lang_code":"ja","word":"人気","pos_title":"名詞","forms":[{"form":"人気","tags":["canonical"],"ruby":[["人気",k]]}],
           "senses":[{"glosses":[meaning]}]} for k,meaning in [("にんき","受歡迎程度"),("ひとけ","人的氣息")]],
        {"lang_code":"en","word":"example","pos_title":"名詞","sounds":[{"ipa":"/x/","tags":["US"]}],
         "senses":[{"glosses":["例子"]},{"tags":["no-gloss"],"glosses":["No definition"]}],
         "forms":[{"form":"examples","tags":["plural"]}]},
        {"lang_code":"en","word":"example","pos_title":"名詞","senses":[{"glosses":["例子"]}],
         "sounds":[{"ipa":"/x/","tags":["US"]}]},
        {"lang_code":"fr","word":"exemple","senses":[{"glosses":["例子"]}]},
    ]
    with gzip.open(source,"wt") as f:
        for row in rows: print(json.dumps(row, ensure_ascii=False),file=f)
    result = build(source,out)
    assert result.returncode==0, result.stderr
    with sqlite3.connect(out) as db:
        assert db.execute("pragma user_version").fetchone()[0]==1
        assert db.execute("select count(*) from entries").fetchone()[0]==4
        assert db.execute("select reading from entries where headword='取り扱う'").fetchone()[0]=="とりあつかう"
        assert db.execute("select count(*) from forms where lang='ja' and form='人気' and rank=0").fetchone()[0]==2
        assert db.execute("select e.headword from forms f join entries e on e.id=f.entry_id where f.form='取り扱った'").fetchone()[0]=="取り扱う"
        assert db.execute("select rank from forms where lang='en' and form='examples'").fetchone()[0]==1
        senses=db.execute("select senses_json from entries where headword='example'").fetchone()[0]
        assert json.loads(senses)==[{"pos":"名詞","gloss":"例子"}]
        assert "只做釋義" not in str(db.execute("select senses_json from entries").fetchall())
    original=out.read_bytes()
    with gzip.open(source,"wt") as f: f.write("not valid JSON\n")
    assert build(source,out).returncode!=0 and out.read_bytes()==original


def test_old_japanese_glosses_supply_verified_readings_without_importing_example_sentences(tmp_path):
    source, out = tmp_path/"old.gz", tmp_path/"dict.sqlite3"
    rows=[{"lang_code":"ja","word":"改札口","pos":"unknown","senses":[{"glosses":["改札口【かいさつぐち】\n剪票口，检票口。"]}]},
          {"lang_code":"ja","word":"取扱う","pos":"unknown","senses":[{"glosses":["取扱う【とりあつかう】\n他五\n1. 操作，使用。\n道具を取扱う\n使用工具。\n2. 处理，办理。"]}]}]
    with gzip.open(source,"wt") as f:
        for row in rows: print(json.dumps(row,ensure_ascii=False),file=f)
    assert build(source,out).returncode==0
    with sqlite3.connect(out) as db:
        entry=db.execute("select reading,senses_json from entries where headword='取扱う'").fetchone()
        assert entry[0]=="とりあつかう"
        assert [x["gloss"] for x in json.loads(entry[1])]==["操作，使用。","处理，办理。"]
        assert db.execute("select entry_id from forms where lang='ja' and form='かいさつぐち' and rank=2").fetchone()


def test_ecdict_source_remains_distinct_and_retains_documented_word_forms(tmp_path):
    import csv
    path=tmp_path/"words.csv"
    with path.open("w",newline="") as fp:
        writer=csv.DictWriter(fp,fieldnames=["word","phonetic","translation","exchange"])
        writer.writeheader()
        writer.writerows([
            {"word":"go","phonetic":"gou","translation":r"vi. 去，走\nn. 尝试","exchange":"p:went/d:gone/i:going/3:goes"},
            {"word":"receipt","phonetic":"ri'si:t","translation":"n. 收据","exchange":"s:receipts"},
            {"word":"information only","phonetic":"","translation":"English text only","exchange":""},
        ])
    out=tmp_path/"ecdict.sqlite3"
    run=subprocess.run([sys.executable,str(SCRIPT),str(path),str(out),"--source-type","ecdict","--snapshot","fixture"],
                       capture_output=True,text=True)
    assert run.returncode==0,run.stderr
    with sqlite3.connect(out) as db:
        assert db.execute("select value from metadata where key='license'").fetchone()[0]=="MIT"
        assert db.execute("select count(*) from entries").fetchone()[0]==2
        found=db.execute("select e.headword,e.senses_json,f.rank from forms f join entries e on e.id=f.entry_id where form='went'").fetchone()
        assert found[0]=="go" and found[2]==1
        assert [s['gloss'] for s in json.loads(found[1])]==["去，走","尝试"]
