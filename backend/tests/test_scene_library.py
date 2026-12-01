from app.db import connect
from app.packs import import_pack_dict


def pack(deck_id, items):
    return {"schema":"kotobit-pack-v1","deck":{"id":deck_id,"name":deck_id,"lang":"ja","category":"anime"},
            "words":[{"lang":"ja","text":word,"meaning_zh":meaning,"reading":reading,"examples":[
                {"external_key":scene,"source_type":"anime","source_title":deck_id,"sentence":line,
                 "translation_zh":"教学译文","media":{"video":scene+".mp4","image":scene+".webp","duration_ms":4000}}]}
                for word,meaning,reading,scene,line in items]}


def test_scene_shelf_deduplicates_footage_preserves_all_targets_and_isolates_private_media(client):
    from test_auth_rbac import register, patch_user
    first=("翼","翅膀","つばさ","flight","翼を広げて飛びます。")
    other=("鳥","鸟","とり","flight","翼を広げて飛びます。")
    second=("波","波浪","なみ","waves","波が見えます。")
    learner, info=register(client.app,"18217778061")
    patch_user(client,info,permissions_override=["vocab.read"])
    with connect() as db:
        import_pack_dict(db,pack("film",[first,other,second]),lambda name:"clips/film/"+name)
        import_pack_dict(db,pack("other-film",[(*first[:3],"foreign","別作品です。")]),lambda name:"clips/other-film/"+name,
                         keep_existing_words=True)
        import_pack_dict(db,pack("private-film",[(*first[:3],"private","私の字幕です。")]),
                         lambda name:f"private-clips/{info['id']}/private-film/"+name,owner_user_id=info["id"])
    url="/api/decks/film/scenes"
    res=learner.get(url,params={"limit":1}).json()
    assert res["total"]==2 and len(res["items"])==1
    scene=res["items"][0]
    assert scene["example"]["video_url"]=="/media/clips/film/flight.mp4"
    assert [term["text"] for term in scene["words"]]==["翼","鳥"]
    assert len({term["example_id"] for term in scene["words"]})==2
    found=learner.get(url,params={"q":"とり"}).json()
    assert found["total"]==1 and len(found["items"][0]["words"])==2
    assert learner.get(url,params={"offset":1}).json()["items"][0]["example"]["sentence"]=="波が見えます。"
    assert learner.get(url,params={"q":"別作品"}).json()["total"]==0
    assert learner.get("/api/decks/private-film/scenes").json()["total"]==1
    assert client.get("/api/decks/private-film/scenes").status_code==404
