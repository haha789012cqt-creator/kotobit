"""Browse a deck's own footage, grouping the words that share each video file."""
import sqlite3

from .catalog import EXAMPLE_SELECT, JsonObject, example_detail

MEMBERS = """ FROM deck_words dw JOIN words w ON w.id=dw.word_id
    JOIN examples e ON e.word_id=w.id JOIN media_assets m ON m.id=e.media_id
    WHERE dw.deck_id=? AND instr(m.video_path, ?)=1 AND lower(m.video_path) LIKE '%.mp4' """


def scene_page(conn: sqlite3.Connection, deck: sqlite3.Row, user_id: int,
               query: str, limit: int, offset: int) -> JsonObject:
    public = deck["owner_user_id"] is None
    prefix = f"clips/{deck['id']}/" if public else f"private-clips/{user_id}/{deck['id']}/"
    members = MEMBERS + (" AND w.owner_user_id IS NULL" if public else " AND (w.owner_user_id IS NULL OR w.owner_user_id=?)")
    parameters = (deck["id"], prefix) if public else (deck["id"], prefix, user_id)
    filtered = members
    search_args = parameters
    if query.strip():
        columns = ("w.text", "w.reading", "w.meaning_zh", "e.sentence", "e.translation_zh", "e.source_title")
        filtered += " AND (" + " OR ".join(f"instr(lower({column}), ?)>0" for column in columns) + ")"
        search_args += (query.strip().lower(),) * len(columns)

    total = conn.execute("SELECT count(DISTINCT m.video_path)" + filtered, search_args).fetchone()[0]
    rows = conn.execute("SELECT m.video_path, min(e.id) AS representative" + filtered
                        + " GROUP BY m.video_path ORDER BY min(dw.sort_order),representative LIMIT ? OFFSET ?",
                        (*search_args, limit, offset)).fetchall()
    result = {"items": [], "total": total, "limit": limit, "offset": offset}
    if not rows:
        return result
    placeholders = ",".join("?" for _ in rows)
    examples = {row["id"]: example_detail(row) for row in conn.execute(
        f"{EXAMPLE_SELECT} WHERE e.id IN ({placeholders})", [row["representative"] for row in rows],
    )}
    words: dict[str, list] = {row["video_path"]: [] for row in rows}
    for row in conn.execute(
        "SELECT m.video_path,w.id AS word_id,w.text,w.reading,min(e.id) AS example_id" + members
        + f" AND m.video_path IN ({placeholders}) GROUP BY m.video_path,w.id ORDER BY min(dw.sort_order),w.id",
        (*parameters, *words),
    ):
        words[row["video_path"]].append({"word_id": row["word_id"], "text": row["text"],
                                         "reading": row["reading"] or "", "example_id": row["example_id"]})
    result["items"] = [{"example": examples[row["representative"]], "words": words[row["video_path"]]} for row in rows]
    return result
