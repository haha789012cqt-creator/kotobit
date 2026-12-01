import json

from app.db import connect
from app.packs import import_pack_dict


def test_only_installed_public_episode_assets_are_listed(client, settings):
    with connect() as db:
        import_pack_dict(db, {"schema": "kotobit-pack-v1", "deck": {"id": "anime-film", "name": "Film"}, "words": []})
    route = "/api/decks/anime-film/episodes"
    assert client.get(route).json() == []
    folder = settings.media_dir / "series" / "anime-film"
    folder.mkdir(parents=True)
    episode = {
        "id": "first", "title": "First episode", "video": "first.mp4", "poster": "first.jpg",
        "captions": "first.vtt", "duration_ms": 9000, "source_url": "https://example.org/show",
        "credits_url": "https://example.org/credits", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "attribution": "Example author", "cues": [{"start_ms": 2000, "end_ms": 6000, "sentence": "こんにちは。",
            "translation_zh": "你好。", "words": ["こんにちは"]}],
    }
    episode.update(caption_scope="verified", captions="first.study.vtt", japanese_captions="first.ja.vtt", chinese_captions="first.zh.vtt")
    for media in ("first.mp4", "first.jpg", "first.study.vtt", "first.ja.vtt", "first.zh.vtt"):
        (folder / media).write_bytes(b"installed")
    (folder / "episodes.json").write_text(json.dumps([episode, dict(episode, id="missing", video="absent.mp4")]))
    assert client.get(route).json() == [episode]
    (folder / "first.zh.vtt").unlink()
    assert "chinese_captions" not in client.get(route).json()[0]
    private = client.get("/api/auth/me").json()["personal_deck_id"]
    assert client.get(f"/api/decks/{private}/episodes").status_code == 404
    (folder / "episodes.json").write_text(json.dumps([dict(episode, video="../first.mp4")]))
    assert client.get(route).status_code == 503
