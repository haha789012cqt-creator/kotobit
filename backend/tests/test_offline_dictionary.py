import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import connect
from test_auth_rbac import patch_user, register

LOOKUP = "/api/words/lookup"
SAVE = "/api/words/dictionary/save"


@pytest.fixture
def lexicon(settings):
    folder = settings.DATA_DIR / "dictionaries"
    folder.mkdir(parents=True,exist_ok=True)
    path = folder / "zhwiktionary.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript("""
            PRAGMA user_version=1;
            CREATE TABLE entries(id INTEGER PRIMARY KEY,lang TEXT,headword TEXT,reading TEXT,reading_key TEXT,senses_json TEXT);
            CREATE TABLE forms(lang TEXT,form TEXT,entry_id INTEGER,rank INTEGER,PRIMARY KEY(lang,form,entry_id));
        """)
        entries = [
            (10,"ja","人気","にんき","にんき","名詞","受欢迎的程度"),(11,"ja","人気","ひとけ","ひとけ","名詞","有人活动的气息"),
            (12,"ja","滑り込む","すべりこむ","すべりこむ","動詞","滑入，赶在结束前进入"),
            (13,"ja","橋","はし","はし","名詞","桥"), (14,"ja","箸","はし","はし","名詞","筷子"),
            (15,"ja","取扱う","とりあつかう","とりあつかう","動詞","处理"),
            (21,"en","stratum","/ˈstreɪtəm/","","noun","层，阶层"),(22,"en","Straße","","","noun","街道"),
        ]
        db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?)",[(i,l,h,r,k,json.dumps([{"pos":p,"gloss":g}],ensure_ascii=False))
                       for i,l,h,r,k,p,g in entries])
        db.executemany("INSERT INTO forms VALUES (?,?,?,?)",[
            ("ja","人気",10,0),("ja","人気",11,0),("ja","にんき",10,2),("ja","ひとけ",11,2),
            ("ja","滑り込む",12,0),("ja","滑り込んだ",12,1),("ja","すべりこむ",12,2),
            ("ja","橋",13,0),("ja","箸",14,0),("ja","はし",13,2),("ja","はし",14,2),
            ("ja","取扱う",15,0),("ja","とりあつかう",15,2),("en","stratum",21,0),("en","strata",21,1),("en","strasse",22,0)])
    return path


def lookup(client, q, lang="ja", **extra):
    response=client.get(LOOKUP, params={"lang":lang,"q":q,**extra})
    assert response.is_success, response.text
    return response.json()


def test_normalized_fallback_disambiguates_without_adding_course_or_review_words(client,lexicon):
    before = client.get("/api/health").json()["db_words"]
    hit = lookup(client,"人気",reading="ﾋﾄｹ")
    assert not hit["found"] and hit["word"] is None and not hit["in_saved_deck"]
    item, = hit["dictionary_entries"]
    assert (item["id"],item["headword"],item["reading"],item["senses"]) == (11,"人気","ひとけ",[{"pos":"名詞","gloss":"有人活动的气息"}])
    assert "zh.wiktionary.org/wiki/" in item["credit"]["url"]
    assert {i["id"] for i in lookup(client,"人気",reading="备注")["dictionary_entries"]} == {10,11}
    variants=lookup(client,"表記未登録",reading="ハシ")["dictionary_entries"]
    assert {(v["headword"],v["match"]) for v in variants}=={("橋","reading"),("箸","reading")}
    variant,=lookup(client,"取り扱う",reading="とりあつかう")["dictionary_entries"]
    assert variant["headword"]=="取扱う" and variant["match"]=="reading"
    assert lookup(client,"ヒトケ")["dictionary_entries"][0]["id"] == 11
    assert lookup(client,"滑り込んだ")["dictionary_entries"][0]["headword"] == "滑り込む"
    assert lookup(client,"未収録の語形",lemma="滑り込む")["dictionary_entries"][0]["id"] == 12
    assert lookup(client," ＳＴＲＡＴＡ ",lang="en")["dictionary_entries"][0]["reading"] == "/ˈstreɪtəm/"
    assert lookup(client,"STRAẞE",lang="en")["dictionary_entries"][0]["id"] == 22
    assert lookup(client,"異なる表記",reading="ひとけ")["dictionary_entries"][0]["match"] == "reading"
    assert client.get("/api/health").json()["db_words"] == before
    assert client.get("/api/review/stats").json()["today_reviewed"] == 0
    with connect() as db:
        assert db.execute("SELECT count(*) FROM words WHERE text IN ('人気','stratum','滑り込む')").fetchone()[0]==0


def test_dictionary_save_is_private_repeatable_and_preserves_manual_data(client,lexicon):
    readonly, user=register(client.app,"18217778061")
    patch_user(client,user,permissions_override=["vocab.read"])
    item=lookup(readonly,"人気",reading="ひとけ")["dictionary_entries"][0]
    payload={"source_id":item["source_id"],"entry_id":item["id"],"fingerprint":item["fingerprint"],"expected_user_id":user["id"]}
    assert readonly.post(SAVE,json=payload).status_code==403
    patch_user(client,user,permissions_override=["vocab.read","vocab.write","review.use"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=[r.json() for r in pool.map(lambda _:readonly.post(SAVE,json=payload),range(2))]
    assert len({r["word_id"] for r in results})==1 and sorted(r["created"] for r in results)==[False,True]
    wid=results[0]["word_id"]
    saved=readonly.get(f"/api/words/{wid}").json()
    assert saved["meaning_zh"] and saved["reading"]=="ひとけ" and not saved["is_public"]
    assert saved["dictionary_credit"]==item["credit"]
    assert saved["deck_ids"]==[user["personal_deck_id"]]
    readonly.patch(f"/api/words/{wid}",json={"meaning_zh":"我自己的解释","notes":"人工笔记","reading":"ていせい"})
    assert readonly.post("/api/review/submit",json={"word_id":wid,"rating":3,"request_id":"keep-state"}).is_success
    prior=readonly.get(f"/api/words/{wid}").json()
    assert readonly.post(SAVE,json=payload).json()["created"] is False
    current=readonly.get(f"/api/words/{wid}").json()
    assert current==prior
    assert current["dictionary_credit"]["license"]=="CC BY-SA 4.0"
    assert current["dictionary_credit"]["url"] in readonly.get(f"/api/packs/export/{user['personal_deck_id']}").json()["words"][0]["notes"]
    assert lookup(readonly,"人気")["word"]["id"]==wid
    assert lookup(client,"人気")["word"] is None
    assert client.post(SAVE,json=payload).status_code==409


def test_existing_private_word_reuses_only_membership_and_course_matches_win(client,lexicon):
    owner=client.get("/api/auth/me").json()
    item=lookup(client,"strata",lang="en")["dictionary_entries"][0]
    existing=client.post("/api/words",json={"lang":"en","text":"Stratum","meaning_zh":"我写的释义","notes":"我写的笔记"}).json()
    assert lookup(client,"stratum",lang="en")["word"]["id"]==existing["id"]
    result=client.post(SAVE,json={"source_id":item["source_id"],"expected_user_id":owner["id"],"entry_id":item["id"],"fingerprint":item["fingerprint"]}).json()
    assert result=={"word_id":existing["id"],"created":False}
    actual=client.get(f"/api/words/{existing['id']}").json()
    assert actual["notes"]=="我写的笔记" and actual["meaning_zh"]=="我写的释义" and not actual.get("dictionary_credit")


def test_missing_invalid_or_replaced_dictionary_is_safe(client,settings,lexicon):
    item=lookup(client,"stratum",lang="en")["dictionary_entries"][0]
    payload={"source_id":item["source_id"],"expected_user_id":client.get("/api/auth/me").json()["id"],"entry_id":item["id"],"fingerprint":item["fingerprint"]}
    with sqlite3.connect(lexicon) as db:
        db.execute("UPDATE entries SET senses_json=? WHERE id=21", (json.dumps([{"pos":"noun","gloss":"新释义"}]),))
    assert client.post(SAVE,json=payload).status_code==409
    with sqlite3.connect(lexicon) as db:db.execute("PRAGMA user_version=2")
    assert not lookup(client,"stratum",lang="en").get("dictionary_entries")
    lexicon.write_bytes(b"not sqlite")
    assert not lookup(client,"stratum",lang="en").get("dictionary_entries")
    lexicon.unlink()
    assert not lookup(client,"stratum",lang="en").get("dictionary_entries") and not lexicon.exists()
    seed=client.get("/api/words?limit=1").json()["items"][0]
    assert lookup(client,seed["text"],lang=seed["lang"])["word"]["id"]==seed["id"]

def test_english_precedence_and_save_fingerprint_bind_the_same_source(client,lexicon):
    import shutil
    primary=lexicon.with_name("ecdict.sqlite3")
    shutil.copyfile(lexicon,primary)
    with sqlite3.connect(primary) as db:
        db.execute("UPDATE entries SET senses_json=? WHERE id=21",(json.dumps([{"pos":"名词","gloss":"地层（英汉）"}]),))
        db.execute("DELETE FROM forms WHERE entry_id=22")
    entry, = lookup(client,"strata",lang="en")["dictionary_entries"]
    assert (entry["source_id"],entry["credit"]["license"],entry["senses"][0]["gloss"])==("ecdict","MIT","地层（英汉）")
    assert "Copyright (c) 2025 Linwei" in entry["credit"]["attribution"]
    assert entry["credit"]["url"]=="https://github.com/skywind3000/ECDICT"
    assert lookup(client,"Straße",lang="en")["dictionary_entries"][0]["source_id"] == "zhwiktionary"
    assert lookup(client,"人気")["dictionary_entries"][0]["source_id"] == "zhwiktionary"
    payload={"source_id":"zhwiktionary","entry_id":entry["id"],"fingerprint":entry["fingerprint"],
             "expected_user_id":client.get("/api/auth/me").json()["id"]}
    assert client.post(SAVE,json=payload).status_code==409
    result=client.post(SAVE,json={**payload,"source_id":"ecdict"})
    assert result.is_success and client.get("/api/words/"+str(result.json()["word_id"])).json()["dictionary_credit"]==entry["credit"]


def test_verified_base_form_is_available_beside_a_cross_reference_headword(client,lexicon):
    with sqlite3.connect(lexicon) as db:
        for i, head, gloss in [(23,"went","go的过去式"),(24,"go","去，走")]:
            db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?)",(i,"en",head,"","",json.dumps([{"pos":"动词","gloss":gloss}])))
        db.executemany("INSERT INTO forms VALUES (?,?,?,?)",[("en","went",23,0),("en","went",24,1),("en","go",24,0)])
    results=lookup(client,"went",lang="en")["dictionary_entries"]
    assert [(e["headword"],e["match"]) for e in results]==[("go","form"),("went","headword")]


def test_malformed_english_source_falls_back_and_does_not_create_dictionary_sidecars(client,lexicon):
    import shutil
    path=lexicon.with_name("ecdict.sqlite3")
    shutil.copyfile(lexicon,path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE entries SET senses_json='broken' WHERE id=21")
    result=lookup(client,"strata",lang="en")["dictionary_entries"]
    assert result[0]["source_id"]=="zhwiktionary"
    with sqlite3.connect(path) as db:
        db.executescript("DROP TABLE forms; CREATE TABLE forms(lang,form,entry_id,rank);")
    assert lookup(client,"strata",lang="en")["dictionary_entries"][0]["source_id"]=="zhwiktionary"
    assert set(p.name for p in lexicon.parent.iterdir())=={"zhwiktionary.sqlite3","ecdict.sqlite3"}
