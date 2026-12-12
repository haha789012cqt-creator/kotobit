from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..auth import User, require_permission
from ..catalog import DeckConflict, JsonObject, VISIBLE_DECK, VISIBLE_WORD, deck_summary, save_deck
from ..config import get_settings
from ..daily_scene import DailyScene, daily_scene
from ..episode_library import EpisodeLesson, LearningEpisode, installed_episodes
from ..db import SEED_DECK_IDS, reserved_deck_id, utc_timestamp
from ..scene_library import scene_page
from ..video_quiz import recording_index
from ..private_library import available, indexed_words
from ..schemas import DeckCreate, Lang, ScenePage, Slug
from . import Db, PageLimit, PageOffset

router = APIRouter(prefix="/decks", tags=["decks"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
Writer = Annotated[User, Depends(require_permission("vocab.write"))]


@router.get("")
def list_decks(conn: Db, user: Reader) -> list[JsonObject]:
    decks = [deck_summary(row) for row in conn.execute(
        f"""SELECT d.*, count(w.id) AS word_count,
                  count(*) FILTER (WHERE r.state <> 0 AND r.due_at <= ?) AS due_count
           FROM decks d LEFT JOIN deck_words dw ON dw.deck_id = d.id
           LEFT JOIN words w ON w.id = dw.word_id AND {VISIBLE_WORD}
           LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?
           WHERE {VISIBLE_DECK} GROUP BY d.id ORDER BY d.created_at, d.id""", (utc_timestamp(), user.id, user.id, user.id),
    )]
    active = available(conn, user)
    for deck in decks:
        meta = deck["meta"]
        meta.pop("recordings", None)
        meta.pop("private_series", None)
        if active and active["deck_id"] == deck["id"] and deck["is_public"]:
            meta["private_series"] = {"title": active["title"], "count": len(active["episodes"]),
                                      "revision": active["revision"], "word_count": len(indexed_words(active))}
        if deck["is_public"] and deck["category"] == "anime":
            clips = recording_index(deck["id"], meta)
            if clips:
                available_words = conn.execute(
                    """SELECT w.text FROM words w JOIN deck_words dw ON dw.word_id=w.id
                       WHERE dw.deck_id=? AND w.owner_user_id IS NULL""", (deck["id"],)
                )
                meta["recordings"] = {w["text"]: clips[w["text"]] for w in available_words if w["text"] in clips}
    return decks


@router.get("/daily-scene")
def todays_anime_scene(conn: Db, user: Reader) -> DailyScene | None:
    return daily_scene(conn, get_settings().media_dir, datetime.now(UTC))


@router.get("/guest-samples")
def guest_samples(conn: Db) -> list[dict[str, str]]:
    """Only the five public word targets used by the built-in guest exercises."""
    return [dict(row) for row in conn.execute("""
        WITH samples(deck, word) AS (VALUES ('anime-kosys','申す'), ('anime-taro-train','鉄橋'),
            ('anime-seitokai-ana','遅刻'), ('en-scene-clips','watch out'), ('en-scene-clips','worry about'))
        SELECT s.deck,s.word FROM samples s JOIN decks d ON d.id=s.deck AND d.owner_user_id IS NULL
        WHERE EXISTS (SELECT 1 FROM deck_words dw JOIN words w ON w.id=dw.word_id
                      WHERE dw.deck_id=d.id AND w.text=s.word AND w.owner_user_id IS NULL)
    """)]


@router.post("", status_code=201)
def create_deck(payload: DeckCreate, conn: Db, user: Writer) -> JsonObject:
    if reserved_deck_id(payload.id):
        raise HTTPException(409, "Deck ID is reserved")
    with conn:
        try:
            save_deck(conn, payload, "custom", owner_user_id=user.id)
        except DeckConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        deck = conn.execute("SELECT * FROM decks WHERE id = ?", (payload.id,)).fetchone()
        return dict(deck_summary(deck), word_count=0, due_count=0)


@router.get("/{deck_id}/scenes", response_model=ScenePage)
def deck_scenes(deck_id: Slug, conn: Db, user: Reader, q: Annotated[str, Query(max_length=200)] = "",
                limit: PageLimit = 12, offset: PageOffset = 0) -> JsonObject:
    conn.execute("BEGIN")
    deck = conn.execute(f"SELECT id,owner_user_id FROM decks d WHERE id=? AND {VISIBLE_DECK}", (deck_id,user.id)).fetchone()
    if deck is None:
        raise HTTPException(404, "Deck not found")
    return scene_page(conn, deck, user.id, q, limit, offset)


@router.get("/{deck_id}/episodes", response_model=list[LearningEpisode], response_model_exclude_none=True)
def deck_episodes(deck_id: Slug, conn: Db, user: Reader) -> list[LearningEpisode]:
    if not conn.execute("SELECT 1 FROM decks WHERE id = ? AND owner_user_id IS NULL", (deck_id,)).fetchone():
        raise HTTPException(404, "Public deck not found")
    try:
        episodes = installed_episodes(get_settings().media_dir / "series" / deck_id)
    except (ValueError, OSError) as exc:
        raise HTTPException(503, "Episode library is temporarily unavailable") from exc
    if episodes:
        lessons: dict[str, list[EpisodeLesson]] = {}
        for row in conn.execute(
            """SELECT id, coalesce(nullif(title_zh, ''), title) AS title, json_extract(episode_window_json, '$.episode_id') AS episode
               FROM reading_passages WHERE deck_id = ? AND is_public = 1 AND source_kind = 'curated'
               AND episode_window_json IS NOT NULL ORDER BY id""", (deck_id,),
        ):
            lessons.setdefault(row["episode"], []).append(EpisodeLesson(id=row["id"], title=row["title"]))
        for episode in episodes:
            episode.lessons = lessons.get(episode.id)
    return episodes


@router.get("/{deck_id}/word-position")
def word_position(
    deck_id: str, text: Annotated[str, Query(min_length=1, max_length=200)], conn: Db, user: Reader,
    lang: Lang | None = None, public_only: bool = False,
) -> dict[str, int]:
    row = conn.execute(
        f"""WITH ranked AS (
                SELECT w.id AS word_id, w.text, w.owner_user_id,
                       row_number() OVER (ORDER BY dw.sort_order, dw.word_id) - 1 AS position
                FROM deck_words dw JOIN decks d ON d.id = dw.deck_id JOIN words w ON w.id = dw.word_id
                WHERE d.id = ? AND {VISIBLE_DECK} AND {VISIBLE_WORD} AND (? IS NULL OR w.lang = ?)
                  AND (NOT ? OR d.owner_user_id IS NULL)
            ) SELECT word_id, position FROM ranked WHERE text = ? AND (NOT ? OR owner_user_id IS NULL)
              ORDER BY position LIMIT 1""",
        (deck_id, user.id, user.id, lang, lang, public_only, text, public_only),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Word not found in this deck")
    return dict(row)


@router.delete("/{deck_id}", status_code=204)
def delete_deck(deck_id: str, conn: Db, user: Writer) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        deck = conn.execute(f"SELECT category, owner_user_id FROM decks d WHERE id = ? AND {VISIBLE_DECK}",
                            (deck_id, user.id)).fetchone()
        if not deck:
            raise HTTPException(404, "Deck not found")
        if deck["owner_user_id"] is None:
            allowed = user.can_admin and (deck_id not in SEED_DECK_IDS or deck["category"] == "custom")
        else:
            allowed = deck_id != user.personal_deck_id and deck["category"] == "custom"
        if not allowed:
            raise HTTPException(403, "This deck cannot be deleted")
        conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
    return Response(status_code=204)
