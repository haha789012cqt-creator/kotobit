from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from ..auth import User, require_permission
from ..catalog import DeckConflict, JsonObject, VISIBLE_DECK, VISIBLE_WORD, deck_summary, save_deck
from ..db import SEED_DECK_IDS, reserved_deck_id, utc_timestamp
from ..schemas import DeckCreate
from . import Db

router = APIRouter(prefix="/decks", tags=["decks"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]
Writer = Annotated[User, Depends(require_permission("vocab.write"))]


@router.get("")
def list_decks(conn: Db, user: Reader) -> list[JsonObject]:
    return [deck_summary(row) for row in conn.execute(
        f"""SELECT d.*, count(w.id) AS word_count,
                  count(*) FILTER (WHERE r.state <> 0 AND r.due_at <= ?) AS due_count
           FROM decks d LEFT JOIN deck_words dw ON dw.deck_id = d.id
           LEFT JOIN words w ON w.id = dw.word_id AND {VISIBLE_WORD}
           LEFT JOIN user_review_states r ON r.word_id = w.id AND r.user_id = ?
           WHERE {VISIBLE_DECK} GROUP BY d.id ORDER BY d.created_at, d.id""", (utc_timestamp(), user.id, user.id, user.id),
    )]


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
