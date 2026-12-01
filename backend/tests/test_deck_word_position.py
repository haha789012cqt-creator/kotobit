from app.db import connect
from test_learning_features import add_deck, add_word, learner


def test_deck_word_position_matches_exact_text_and_visible_deck_order(learner, client):
    session, user = learner
    add_deck("cue-position")
    words = [add_word(text, lang=lang, deck_id="cue-position") for text, lang in [
        ("甲板", "ja"), ("甲", "ja"), ("other", "en"), ("乙", "ja")]]
    hidden = add_word("丙", lang="ja", owner_id=client.get("/api/auth/me").json()["id"], deck_id="cue-position")
    with connect() as conn:
        conn.executemany("UPDATE deck_words SET sort_order = ? WHERE deck_id = 'cue-position' AND word_id = ?",
                         [(3, words[1]), (2, words[2]), (3, words[3]), (1, hidden)])
    url = "/api/decks/cue-position/word-position"
    for lang in ("ja", None):
        filters = {"lang": lang} if lang else {}
        page = session.get("/api/words", params={"deck_id": "cue-position", **filters}).json()
        ids = [word["id"] for word in page["items"]]
        for text, target in [("甲", words[1]), ("乙", words[3])]:
            reply = session.get(url, params={"text": text, **filters})
            assert reply.status_code == 200, reply.text
            assert reply.json() == {"word_id": target, "position": ids.index(target)}
    for query in ["丙", "other", "甲板甲"]:
        assert session.get(url, params={"text": query, "lang": "ja"}).status_code == 404
    add_deck("private-cues", owner_id=client.get("/api/auth/me").json()["id"])
    add_word("丁", lang="ja", deck_id="private-cues")
    assert session.get("/api/decks/private-cues/word-position", params={"text": "丁"}).status_code == 404
