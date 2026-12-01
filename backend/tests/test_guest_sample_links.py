from app.db import connect
from app.packs import import_pack_dict


def test_anonymous_continue_links_only_advertise_published_sample_words(app_client, client):
    owner = client.get("/api/auth/me").json()["id"]
    with connect() as db:
        import_pack_dict(db, {"schema": "kotobit-pack-v1", "deck": {"id": "anime-kosys", "name": "动画", "lang": "ja"},
                              "words":[{"lang":"ja","text":"申す","meaning_zh":"说（谦语）"}]})
        import_pack_dict(db, {"schema": "kotobit-pack-v1", "deck": {"id": "anime-taro-train", "name": "个人藏片","lang":"ja"},
                              "words":[{"lang":"ja","text":"鉄橋","meaning_zh":"铁桥"}]},owner_user_id=owner)
    app_client.cookies.clear()
    assert app_client.get("/api/decks/guest-samples").json()==[{"deck":"anime-kosys","word":"申す"}]
