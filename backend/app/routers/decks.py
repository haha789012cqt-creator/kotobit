import sqlite3

from fastapi import APIRouter, HTTPException, Response

from ..catalog import JsonObject, deck_summary, save_deck
from ..db import CUSTOM_DECK_ID, utc_timestamp
from ..schemas import DeckCreate
from . import Db

router = APIRouter(prefix="/decks", tags=["decks"])


@router.get("")
def list_decks(conn: Db) -> list[JsonObject]:
    return [deck_summary(row) for row in conn.execute(
        """SELECT d.*, count(dw.word_id) AS word_count,
                  count(*) FILTER (WHERE r.state <> 0 AND r.due_at <= ?) AS due_count
           FROM decks d LEFT JOIN deck_words dw ON dw.deck_id = d.id
           LEFT JOIN review_states r ON r.word_id = dw.word_id
           GROUP BY d.id ORDER BY d.created_at, d.id""", (utc_timestamp(),),
    )]


@router.post("", status_code=201)
def create_deck(payload: DeckCreate, conn: Db) -> JsonObject:
    with conn:
        try:
            save_deck(conn, payload, "custom")
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Deck ID already exists") from exc
        deck = conn.execute("SELECT * FROM decks WHERE id = ?", (payload.id,)).fetchone()
        return dict(deck_summary(deck), word_count=0, due_count=0)


@router.delete("/{deck_id}", status_code=204)
def delete_deck(deck_id: str, conn: Db) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        deck = conn.execute("SELECT category FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if not deck:
            raise HTTPException(404, "Deck not found")
        if deck_id == CUSTOM_DECK_ID or deck["category"] != "custom":
            raise HTTPException(403, "This deck cannot be deleted")
        conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
    return Response(status_code=204)
