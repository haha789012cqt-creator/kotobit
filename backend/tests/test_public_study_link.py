from test_learning_features import add_deck, add_word

def test_public_link_position_excludes_private_decks_and_words(client):
    owner = client.get("/api/auth/me").json()["id"]
    add_deck("share-public")
    add_deck("share-private", owner)
    for deck, term, private in [("share-public", "公开", False), ("share-public", "私人", True),
                                ("share-private", "隐藏", False)]:
        word_id = add_word(term, lang="ja", deck_id=deck, owner_id=owner if private else None)
        assert client.get(f"/api/words/{word_id}").json().get("is_public") is (not private)
        url = f"/api/decks/{deck}/word-position"
        assert client.get(url, params={"text": term}).status_code == 200
        status = client.get(url, params={"text": term, "public_only": "true"}).status_code
        assert status == (200 if deck == "share-public" and not private else 404)
