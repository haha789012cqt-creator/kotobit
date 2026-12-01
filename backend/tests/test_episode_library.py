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
    episode.update(cue_style="narration", caption_scope="verified", captions="first.study.vtt", japanese_captions="first.ja.vtt", chinese_captions="first.zh.vtt")
    for media in ("first.mp4", "first.jpg", "first.study.vtt", "first.ja.vtt", "first.zh.vtt"):
        (folder / media).write_bytes(b"installed")
    (folder / "episodes.json").write_text(json.dumps([episode, dict(episode, id="missing", video="absent.mp4")]))
    returned, = client.get(route).json()
    assert returned.pop("caption_revision")
    assert returned == episode
    owner = client.get("/api/auth/me").json()["id"]
    with connect() as db:
        lesson_id = db.execute(
            """INSERT INTO reading_passages(user_id,lang,title,title_zh,deck_id,source_kind,is_public,episode_window_json,created_at,updated_at)
               VALUES (?, 'ja', '聞く', '听懂电话', 'anime-film', 'curated', 1, ?, '2026-12-01', '2026-12-01') RETURNING id""",
            (owner, json.dumps({"episode_id": "first", "start_ms": 1000, "end_ms": 4000})),
        ).fetchone()[0]
    assert client.get(route).json()[0]["lessons"] == [{"id": lesson_id, "title": "听懂电话"}]
    with connect() as db:
        db.execute("UPDATE reading_passages SET is_public = 0 WHERE id = ?", (lesson_id,))
    assert "lessons" not in client.get(route).json()[0]
    (folder / "first.zh.vtt").unlink()
    assert "chinese_captions" not in client.get(route).json()[0]
    private = client.get("/api/auth/me").json()["personal_deck_id"]
    assert client.get(f"/api/decks/{private}/episodes").status_code == 404
    (folder / "episodes.json").write_text(json.dumps([dict(episode, video="../first.mp4")]))
    assert client.get(route).status_code == 503


def test_updated_subtitles_are_revalidated_without_refetching_unchanged_bytes(client, settings):
    folder = settings.media_dir / "series" / "test"
    folder.mkdir(parents=True)
    captions = folder / "episode.zh.vtt"
    captions.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n你好。\n")
    url = "/media/series/test/episode.zh.vtt"
    first = client.get(url)
    assert "no-cache" in first.headers["cache-control"]
    assert client.get(url, headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    captions.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n您好，感谢来电。\n")
    refreshed = client.get(url, headers={"If-None-Match": first.headers["etag"]})
    assert refreshed.status_code == 200 and "感谢来电" in refreshed.text
