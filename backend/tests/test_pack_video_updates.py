"""Releasing new timestamps should only update a public deck's video list."""
import json

import pytest

from app import bulk_import
from app.db import connect


def test_metadata_refresh_preserves_the_live_words_examples_and_other_deck_settings(settings, tmp_path):
    path = tmp_path / "anime.json"
    deck = {"id": "original-anime", "name": "Live title", "meta": {"editor_note": "keep me"}}
    word = {"lang": "ja", "text": "会議", "meaning_zh": "会议", "examples": [
        {"sentence": "会議を始めます。", "translation_zh": "会议开始。"}]}
    data = {"schema": "kotobit-pack-v1", "deck": deck, "words": [word]}
    path.write_text(json.dumps(data))
    assert bulk_import.main([str(path)]) == 0
    videos = [{"youtube_id": "SSePdGrgYLA", "title": "PV 1", "source_url": "https://nama-anaru.com/"}]
    deck.update(name="Old title", meta={"official_videos": videos})
    word["meaning_zh"] = "Old dictionary entry"
    word["examples"][0]["translation_zh"] = "Old translation"
    path.write_text(json.dumps(data))
    assert bulk_import.main(["--update-official-videos", str(path)]) == 0
    with connect() as db:
        row = db.execute("SELECT name,meta_json FROM decks WHERE id='original-anime'").fetchone()
        assert (row["name"], json.loads(row["meta_json"])) == ("Live title", {"editor_note": "keep me", "official_videos": videos})
        assert db.execute("SELECT meaning_zh FROM words WHERE text='会議'").fetchone()[0] == "会议"
        assert db.execute("SELECT translation_zh FROM examples WHERE sentence='会議を始めます。'").fetchone()[0] == "会议开始。"
    deck["id"] = "missing-show"
    path.write_text(json.dumps(data))
    with pytest.raises(SystemExit):
        bulk_import.main(["--update-official-videos", str(path)])
    with connect() as db:
        assert db.execute("SELECT id FROM decks WHERE id='missing-show'").fetchone() is None
