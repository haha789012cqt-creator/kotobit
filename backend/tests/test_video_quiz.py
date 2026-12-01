import json

import pytest

from app.config import PROJECT_DIR
from app.db import connect
from app.pack_archive import import_zip_pack
from app.packs import import_pack_dict
from test_auth_rbac import patch_user, register

LOCAL = "anime-kosys"
OFFICIAL = "anime-seitokai-ana"


@pytest.fixture
def anime_packs(client, settings):
    with connect() as db:
        with (PROJECT_DIR / "packs/anime-kosys.zip").open("rb") as source:
            import_zip_pack(db, source, settings.DATA_DIR, keep_existing_words=True)
        pack = json.loads((PROJECT_DIR / "packs/anime_seitokai_ana_pack.json").read_text())
        import_pack_dict(db, pack, keep_existing_words=True)
    return pack


def test_local_video_questions_exclude_other_deck_media_and_keep_fsrs_order(client, anime_packs):
    endpoint = "/api/review/quiz"
    ordinary = client.get(endpoint, params={"deck_id":LOCAL,"limit":2}).json()
    assert "video_cue" not in ordinary[0]
    first = ordinary[0]["id"]
    with connect() as db:
        db.execute("""UPDATE media_assets SET video_path=replace(video_path,'clips/anime-kosys/','clips/anime-kosys-other/')
                      WHERE id IN (SELECT media_id FROM examples WHERE word_id=?)""", (first,))
    params = {"video_only":True,"deck_id":LOCAL,"limit":1}
    card, = client.get(endpoint, params=params).json()
    assert card["id"] != first
    assert card["examples"][0]["video_url"].startswith("/media/clips/anime-kosys/")
    assert card["examples"][0]["source_meta"]["attribution"] and card["distractors"]
    assert client.post("/api/review/submit", json={"word_id":card["id"], "rating":3,"request_id":"clip-one"}).is_success
    assert client.get(endpoint, params=params).json()[0]["id"] != card["id"]
    assert client.get(endpoint, params={"deck_id":LOCAL,"limit":1}).json()[0]["id"] == first


def test_official_quiz_only_uses_verified_cues_for_the_selected_deck(client, anime_packs):
    deck = anime_packs["deck"]
    terms = {cue["word"] for video in deck["meta"]["official_videos"] for cue in video.get("cues", [])}
    card_limit = {"deck_id":OFFICIAL,"video_only":True,"limit":100}
    with connect() as db:
        meta = deck["meta"]
        first_video = meta["official_videos"][0]
        invalid = {"word":"議題", "start":-1,"end":2}
        first_video["cues"].append(invalid)
        meta["official_videos"].append({**first_video, "youtube_id":"not-valid", "cues":[{**invalid,"start":0}]})
        meta["official_videos"].append({**first_video, "source_url":"https://example.org:bad/film", "cues":[{**invalid,"start":0}]})
        db.execute("UPDATE decks SET meta_json=? WHERE id=?", (json.dumps(meta), OFFICIAL))
    cards = client.get("/api/review/quiz", params=card_limit).json()
    assert {c["text"] for c in cards} == terms
    for card in cards:
        cue = card["video_cue"]
        assert cue["youtube_id"] in {v["youtube_id"] for v in deck["meta"]["official_videos"][:2]}
        assert 0 <= cue["start"] < cue["end"] and cue["source_url"].startswith("https://")
        assert card["examples"][0]["sentence"] and card["examples"][0]["translation_zh"]
        assert not any(e["video_url"] for e in card["examples"])


def test_video_scope_preserves_permissions_and_plan_queue(client, anime_packs):
    endpoint = "/api/review/quiz"
    for extra in [{}, {"deck_id":LOCAL,"word_ids":"1"}, {"deck_id":LOCAL,"daily_plan":True}]:
        assert client.get(endpoint, params={"video_only":True, **extra}).status_code == 422
    member, user = register(client.app, "18217778903")
    assert member.get(endpoint, params={"deck_id":LOCAL,"video_only":True}).status_code == 403
    patch_user(client,user,permissions_override=["review.use"])
    assert member.get(endpoint, params={"deck_id":LOCAL,"video_only":True,"limit":1}).is_success
    assert member.get(endpoint, params={"deck_id":"saved-u1","video_only":True}).status_code == 404
    assert member.get(endpoint, params={"daily_plan":True,"limit":1}).is_success


def test_resume_video_quiz_reloads_exact_already_rated_words_only_in_the_original_deck(client, anime_packs):
    url = "/api/review/quiz"
    scope = {"deck_id": LOCAL, "video_only": True}
    cards = client.get(url, params={**scope, "limit": 2}).json()
    ids = [c["id"] for c in cards]
    assert client.post("/api/review/submit", json={"word_id": ids[0], "rating": 4, "request_id": "resume-one"}).is_success
    params = {**scope, "resume": True, "word_ids": ",".join(map(str, reversed(ids)))}
    res = client.get(url, params=params)
    assert res.is_success, res.text
    assert [c["id"] for c in res.json()] == ids[::-1]
    assert all(c["examples"][0]["video_url"].startswith("/media/clips/anime-kosys/") for c in res.json())
    outside = client.get("/api/review/quiz", params={"deck_id": OFFICIAL, "video_only": True, "limit": 1}).json()[0]["id"]
    assert client.get(url, params={**params, "word_ids": str(outside)}).json() == []
