"""Real packs and account-scoped arcade progress."""
import uuid

from app.config import PROJECT_DIR
from app.db import connect
from app.pack_archive import import_zip_pack
from test_auth_rbac import patch_user, register

API = "/api/arcade"


def install(settings):
    with connect() as db:
        for name in ("anime-kosys", "en-scene-clips"):
            with (PROJECT_DIR / "packs" / (name + ".zip")).open("rb") as pack:
                import_zip_pack(db, pack, settings.DATA_DIR, keep_existing_words=True)


def test_arcade_uses_the_installed_original_clips_and_personal_bookmarks(client, settings):
    owner = client.get("/api/auth/me").json()["id"]
    assert client.get(API).json()["cards"] == []
    install(settings)
    response = client.get(API, params={"expected_user_id": owner})
    assert response.headers["Content-Encoding"] == "gzip"
    data = response.json()
    assert data["revision"] == data["profile"]["xp"] == 0
    assert len(data["cards"]) == 182
    assert len({c["audio"] for c in data["cards"]}) == 142
    for lang in ("ja", "en"):
        cards = [card for card in data["cards"] if card["lang"] == lang]
        assert len([c for c in cards if c["island"]]) == 18
        for card in cards:
            if card["parts"]:
                assert ("" if lang == "ja" else " ").join(card["parts"]) == card["line"]
            assert card["audio"].startswith("/media/clips/")
            assert card["video"].endswith(".mp4")
            assert card["line"] and card["zh"]
        sample = next(c for c in cards if c["island"])
        for slot in ("audio", "video", "image"):
            assert client.get(sample[slot], headers={"Range": "bytes=0-15"}).status_code == 206
        assert not sample["saved"]
        client.post(f"/api/words/{sample['id']}/save").raise_for_status()
        assert next(c for c in client.get(API).json()["cards"] if c["id"] == sample["id"])["saved"]


def test_arcade_actions_require_the_current_reader(client, settings):
    session, user = register(client.app, "18217778461")
    assert session.get(API).status_code == 403
    patch_user(client, user, permissions_override=["vocab.read"])
    assert session.get(API).status_code == 200
    other = client.get("/api/auth/me").json()["id"]
    assert session.get(API, params={"expected_user_id": other}).status_code == 409
    assert session.post(API, json={"expected_user_id": other, "action": "goal", "goal": 8,
                                  "revision": 0, "request_id": str(uuid.uuid4()), "lang": "ja"}).status_code == 409



class Arcade:
    def __init__(self, client, settings):
        install(settings)
        self.client = client
        self.owner = client.get("/api/auth/me").json()["id"]
        self.data = client.get(API).json()

    def send(self, action, lang="ja", **values):
        self.last = dict(action=action, expected_user_id=self.owner, lang=lang, revision=self.data["revision"],
                         request_id=str(uuid.uuid4()), **values)
        response = self.client.post(API, json=self.last)
        assert response.status_code == 200, response.text
        self.data.update(response.json())
        return self.data["profile"]

    def run(self, lang="ja"):
        path = self.data["profile"]["paths"][lang]
        return path["runs"][str(path["current"])]

    def answer(self, correct=True):
        run = self.run()
        choice = next(i for i in run["options"] if (i == run["word"]) == correct and i not in run["hidden"])
        self.send("answer", choice=choice)
        return self.run()


def test_battle_receipt_stale_tab_and_first_clear(client, settings):
    a = Arcade(client, settings)
    a.send("stage", stage=0)
    a.send("hint")
    assert len(a.run()["hidden"]) == 2
    assert a.answer()["foe"] == 80
    replay = client.post(API, json=a.last).json()
    assert replay["revision"] == a.data["revision"] and replay["profile"]["xp"] == 10
    assert client.post(API, json={**a.last, "request_id": str(uuid.uuid4())}).status_code == 409
    assert client.post(API, json={**a.last, "choice": 0}).status_code in (409, 422)
    a.send("next")
    a.answer()
    a.send("next")
    assert a.answer()["move"]["crit"]
    a.send("next")
    assert a.answer()["result"] == "win"
    a.send("next")
    assert a.data["profile"]["xp"] == 60
    a.send("stage", stage=0)
    a.answer()
    assert a.data["profile"]["xp"] == 60
    assert client.get(API).json()["profile"] == a.data["profile"]
    assert client.post(API, json={**a.last, "action": "stage", "stage": 5, "revision": a.data["revision"],
                                  "request_id": str(uuid.uuid4())}).status_code == 409
    with connect() as db:
        assert not db.execute("SELECT 1 FROM user_review_logs").fetchone()


def test_correction_returns_two_turns_later_and_credits_once(client, settings):
    a = Arcade(client, settings)
    a.send("stage", stage=0)
    missed = a.answer(False)["word"]
    assert a.run()["hp"] == 75
    for _ in range(2):
        a.send("next")
        assert a.run()["word"] != missed
        a.answer()
    a.send("next")
    assert a.run()["word"] == missed and a.run()["retry"]
    assert a.answer()["move"]["xp"] == 15
    assert a.run()["hp"] == 95 and not a.data["profile"]["missed"]
    a.send("stage", lang="en", stage=0)
    assert a.run("en")["word"] != missed
    a.send("goal", goal=8)
    assert a.data["profile"]["goal"] == 8
    second, account = register(client.app, "18217778462")
    patch_user(client, account, permissions_override=["vocab.read"])
    assert second.get(API).json()["profile"]["xp"] == 0


def test_practice_uses_verified_answers_and_shares_xp_with_battle(client, settings):
    a = Arcade(client, settings)
    a.send("stage", stage=0)
    word = a.run()["word"]
    other = next(i for i in a.run()["options"] if i != word)
    results = [{"word": word, "choice": other}, {"word": word, "choice": word}]
    a.send("practice", mode="match", answers=results)
    assert a.data["profile"]["xp"] == 15
    assert a.data["profile"]["history"][0]["right"] == 1
    a.answer()
    assert a.run()["move"]["xp"] == 0
    invalid = dict(a.last, action="practice", mode="dash", revision=a.data["revision"],
                   request_id=str(uuid.uuid4()), answers=[{"word": 999999, "choice": 999999}])
    assert client.post(API, json=invalid).status_code == 409
    assert client.get(API).json()["revision"] == a.data["revision"]


def test_two_tabs_retry_a_turn_without_duplicate_credit(client, settings):
    from concurrent.futures import ThreadPoolExecutor

    game = Arcade(client, settings)
    game.send("stage", stage=0)
    cmd = dict(game.last, action="answer", revision=1, choice=game.run()["word"], request_id=str(uuid.uuid4()))
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(API, json=cmd), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert [r.json()["revision"] for r in results] == [2, 2]
    assert client.get(API).json()["profile"]["xp"] == 10


def test_midnight_refreshes_daily_rewards_without_touching_runs(client, settings, monkeypatch):
    from datetime import UTC, datetime
    from app.routers import arcade

    class Clock(datetime):
        instant = datetime(2026, 12, 12, 15, 59, 59, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr(arcade, "datetime", Clock)
    game = Arcade(client, settings)
    game.send("stage", stage=0)
    word = game.answer()["word"]
    assert game.data["profile"]["day"] == "2026-12-12"
    Clock.instant = datetime(2026, 12, 12, 16, 0, 0, tzinfo=UTC)
    refreshed = client.get(API).json()["profile"]
    assert refreshed["day"] == "2026-12-13"
    assert not refreshed["earned"] and not refreshed["seen"]
    assert refreshed["paths"] == game.data["profile"]["paths"]
    assert game.send("practice", mode="review", answers=[{"word": word, "choice": word}])["xp"] == 20
