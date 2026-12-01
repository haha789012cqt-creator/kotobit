from datetime import UTC, datetime
from pathlib import Path

from app.db import connect
from app.packs import import_pack_dict


def add_scene_pack(settings, deck_id, words, *, source="作品日语原声", owner=None):
    def extract(name):
        prefix = Path("private-clips", str(owner), deck_id) if owner is not None else Path("clips", deck_id)
        relative = prefix / name
        filename = settings.media_dir / relative
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(b"test media")
        return relative.as_posix()
    payload = {"schema":"kotobit-pack-v1","deck":{"id":deck_id,"name":deck_id,"lang":"ja","category":"anime",
                "meta":{"has_local_video":True}},"words":[{
                    "lang":"ja","text":term,"meaning_zh":"测试释义","examples":[{"source_type":"anime","sentence":term+"です。",
                    "translation_zh":"测试译文","external_key":key,"source_meta":{"audio_source":source},
                    "media":{"video":key+".mp4","duration_ms":3500}}]} for term,key in words]}
    with connect() as db: import_pack_dict(db,payload,extract,owner_user_id=owner)


def test_daily_scene_comes_from_an_installed_public_movie_and_rotates_at_local_midnight(client, settings, monkeypatch):
    import app.routers.decks as routes
    today = [datetime(2026,12,1,15,59,59,tzinfo=UTC)]
    class TestClock(datetime):
        @classmethod
        def now(cls,tz=None): return today[0].astimezone(tz)
    monkeypatch.setattr(routes,"datetime",TestClock,raising=False)
    route="/api/decks/daily-scene"
    assert client.get(route).json() is None
    owner=client.get("/api/auth/me").json()["id"]
    add_scene_pack(settings,"private-anime",[("秘密","private")],owner=owner)
    assert client.get(route).json() is None
    add_scene_pack(settings,"native-anime",[("声","one"),("音","one"),("話","two")])
    add_scene_pack(settings,"narrated-anime",[("走る","run")],source="原创日语合成旁白")
    one=client.get(route).json()
    assert one["study_date"]=="2026-12-01" and one["deck_id"]=="native-anime" and one["audio_kind"]=="original"
    assert client.get(route).json()==one
    with connect() as db:
        path1=db.execute("SELECT video_path FROM media_assets m JOIN examples e ON e.media_id=m.id WHERE e.id=?",(one["example_id"],)).fetchone()[0]
    today[0]=datetime(2026,12,1,16,0,1,tzinfo=UTC)
    two=client.get(route).json()
    assert two["study_date"]=="2026-12-02" and two["deck_id"]=="native-anime"
    with connect() as db:
        path2=db.execute("SELECT video_path FROM media_assets m JOIN examples e ON e.media_id=m.id WHERE e.id=?",(two["example_id"],)).fetchone()[0]
    assert path1 != path2
    add_scene_pack(settings,"another-anime",[("昼","noon")])
    assert client.get(route).json()==two


def test_unavailable_original_media_falls_back_without_publishing_private_samples(client, settings):
    add_scene_pack(settings, "daily-real", [("駅", "station")])
    add_scene_pack(settings, "daily-dub", [("森", "forest")], source="原创日语合成旁白")
    assert client.get("/api/decks/daily-scene").json()["deck_id"] == "daily-real"
    (settings.media_dir / "clips/daily-real/station.mp4").write_bytes(b"")
    replacement = client.get("/api/decks/daily-scene").json()
    assert (replacement["deck_id"], replacement["audio_kind"]) == ("daily-dub", "narration")
    client.cookies.clear()
    assert client.get("/api/decks/daily-scene").status_code == 401
