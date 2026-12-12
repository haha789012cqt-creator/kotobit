"""Verified dialogue cards and the rules of the six-island vocabulary game."""
import json
import random
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .auth import study_day_start
from .db import utc_timestamp
from .schemas import Lang

# The curated order is independent of local word IDs and of the pack's current sort order.
CARDS = json.loads(Path(__file__).with_name("arcade_cards.json").read_text(encoding="utf-8"))
CURATED = {(key[:2], c["text"], c["example"]): key for key, c in CARDS.items()}
LEVELS = (0, 30, 80, 150, 240)
STAGES = (
    (100, 25, [16, 17, 0, 35], [17, 10, 27, 43]),
    (120, 30, [15, 12, 10, 4, 16], [36, 40, 44, 49, 10]),
    (130, 30, [47, 23, 19, 11, 35, 0], [35, 8, 21, 31, 27, 17]),
    (150, 32, [58, 18, 14, 4, 15, 10], [47, 22, 13, 44, 27, 40]),
    (170, 34, [100, 114, 27, 11, 35, 58, 23], [62, 61, 50, 35, 36, 43, 49]),
    (200, 35, [27, 19, 114, 47, 12, 18, 17, 100], [22, 13, 8, 50, 31, 61, 21, 47]),
)
Mode = Literal["listen", "match", "order", "dash", "review"]
Kind = Literal["read", "hear", "recall"]


class Card(BaseModel):
    id: int
    example_id: int
    deck: str
    lang: Lang
    text: str
    yomi: str
    meaning: str
    line: str
    zh: str
    source: str
    audio: str
    video: str
    image: str
    duration: int
    parts: list[str]
    island: str | None
    saved: bool


class Move(BaseModel):
    choice: int
    correct: bool
    xp: int = 0
    damage: int = 0
    heal: int = 0
    blocked: bool = False
    crit: bool = False
    review: bool = False
    level_up: bool = False


class Retry(BaseModel):
    word: int
    due: int
    kind: Kind


class Battle(BaseModel):
    stage: int
    foe: int
    hp: int
    queue: list[int]
    word: int = 0
    kind: Kind = "read"
    options: list[int] = []
    hidden: list[int] = []
    waiting: list[Retry] = []
    errors: list[int] = []
    correct: int = 0
    total: int = 0
    combo: int = 0
    best: int = 0
    xp: int = 0
    bonus: int = 0
    shield_used: bool = False
    potion_used: bool = False
    hint_used: bool = False
    retry: bool = False
    move: Move | None = None
    result: Literal["win", "loss"] | None = None
    finished: bool = False


class Campaign(BaseModel):
    current: int = 0
    best: dict[int, int] = {}
    runs: dict[int, Battle] = {}


class Record(BaseModel):
    lang: Lang
    mode: Mode | Literal["quest"]
    stage: int | None = None
    win: bool | None = None
    at: str = Field(default_factory=utc_timestamp)
    right: int
    total: int
    streak: int
    xp: int


class Profile(BaseModel):
    xp: int = 0
    goal: int = 5
    day: str = ""
    seen: set[int] = set()
    earned: set[int] = set()
    fixed: set[int] = set()
    missed: list[int] = []
    history: list[Record] = []
    paths: dict[Lang, Campaign] = {"ja": Campaign(), "en": Campaign()}

    def today(self, now: datetime) -> None:
        day = study_day_start(now).date().isoformat()
        if self.day != day:
            self.day = day
            self.seen.clear()
            self.earned.clear()
            self.fixed.clear()

    def level(self) -> int:
        return sum(self.xp >= threshold for threshold in LEVELS) + max(0, self.xp - LEVELS[-1]) // 100

    def mark(self, word: int, correct: bool) -> int:
        self.seen.add(word)
        missed = word in self.missed
        if missed:
            self.missed.remove(word)
        if not correct:
            self.missed.insert(0, word)
            return 0
        gain = 0 if word in self.earned else 10
        self.earned.add(word)
        if missed and word not in self.fixed:
            gain += 5
            self.fixed.add(word)
        self.xp += gain
        return gain

    def record(self, result: Record) -> None:
        self.history = [result, *self.history[:119]]


def catalog(conn: sqlite3.Connection, personal_deck: str) -> dict[int, Card]:
    rows = conn.execute("""
        SELECT w.id, w.text, w.lang, w.reading, w.meaning_zh, d.id AS deck, e.id AS example_id,
               e.sentence, e.translation_zh, e.source_title, e.external_key, m.audio_path,
               m.video_path, m.image_path, m.duration_ms,
               EXISTS(SELECT 1 FROM deck_words s WHERE s.word_id=w.id AND s.deck_id=?) AS saved
        FROM decks d JOIN deck_words dw ON dw.deck_id=d.id JOIN words w ON w.id=dw.word_id
        JOIN examples e ON e.word_id=w.id JOIN media_assets m ON m.id=e.media_id
        WHERE d.owner_user_id IS NULL AND w.owner_user_id IS NULL AND d.lang=w.lang AND e.lang=w.lang
          AND ((d.id='anime-kosys' AND w.lang='ja' AND e.source_type='anime'
                AND json_extract(e.source_meta_json,'$.audio_source')='作品日语原声')
            OR (d.id='en-scene-clips' AND w.lang='en' AND e.source_type='drama'
                AND json_extract(e.source_meta_json,'$.source_url') IN
                    ('https://mango.blender.org/sharing/','https://orange.blender.org/blog/creative-commons-license-2/')))
          AND length(trim(e.sentence))>0 AND length(trim(e.translation_zh))>0
        -- Prefer dialogue that would be lost if every shared word picked the same clip.
        ORDER BY d.id, dw.sort_order, count(*) OVER (PARTITION BY m.audio_path), e.id
    """, (personal_deck,))
    cards: dict[int, Card] = {}
    for row in rows:
        key = CURATED.get((row["lang"], row["text"], row["external_key"]))
        if row["id"] in cards and not key:
            continue
        prefix = f"clips/{row['deck']}/"
        audio, video, image = row["audio_path"], row["video_path"], row["image_path"]
        if not (audio and video and audio.startswith(prefix) and audio.endswith(".mp3")
                and video.startswith(prefix) and video.endswith(".mp4")):
            continue
        spec = CARDS[key] if key else {}
        parts = spec.get("parts", [])
        if ("" if row["lang"] == "ja" else " ").join(parts) != row["sentence"]:
            parts = []
        cards[row["id"]] = Card(
            id=row["id"], example_id=row["example_id"], deck=row["deck"], lang=row["lang"],
            text=row["text"], yomi=row["reading"] or "", meaning=spec.get("gloss", row["meaning_zh"]),
            line=row["sentence"], zh=row["translation_zh"], source=row["source_title"].split(" · ")[0],
            audio="/media/" + quote(audio), video="/media/" + quote(video),
            image="/media/" + quote(image) if image and image.startswith(prefix) else "",
            duration=row["duration_ms"], parts=parts, island=key, saved=bool(row["saved"]),
        )
    return cards


def stage_cards(cards: dict[int, Card], lang: Lang) -> list[list[int]]:
    by_key = {c.island: c.id for c in cards.values() if c.island}
    groups = []
    for stage in STAGES:
        keys = [lang + str(n) for n in stage[2 if lang == "ja" else 3]]
        groups.append([by_key[key] for key in keys] if all(key in by_key for key in keys) else [])
    return groups


def conflict() -> None:
    raise HTTPException(409, "请重新加载游戏，当前题目或进度已变化。")


def question(run: Battle, cards: dict[int, Card]) -> None:
    retry = next((entry for entry in run.waiting if entry.due <= run.total), None)
    run.retry = retry is not None
    run.move = None
    run.hidden = []
    if retry:
        run.waiting.remove(retry)
        run.word = retry.word
        run.kind = "recall" if retry.kind == "read" else "read"
    else:
        if not run.queue:
            blocked = {run.word, *(r.word for r in run.waiting)}
            run.queue = [c.id for c in cards.values() if c.island and c.id not in blocked]
            random.shuffle(run.queue)
        if not run.queue:
            conflict()
        run.word = run.queue.pop(0)
        run.kind = ("read", "hear", "recall", "hear", "read", "recall")[run.total % 6]
    if run.word not in cards:
        conflict()
    field = {"read": "meaning", "recall": "text", "hear": "zh"}[run.kind]
    target = cards[run.word]
    # Shared recordings and equivalent translations must not become distractors.
    labels = {getattr(target, field)}
    distractors = list(cards.values())
    random.shuffle(distractors)
    run.options = [run.word]
    for other in distractors:
        label = getattr(other, field)
        if label not in labels and other.audio != target.audio:
            run.options.append(other.id)
            labels.add(label)
            if len(run.options) == 4:
                break
    if len(run.options) < 4:
        conflict()
    random.shuffle(run.options)


def answer(user: Profile, run: Battle, lang: Lang, choice: int) -> None:
    if run.move or choice not in run.options or choice in run.hidden:
        conflict()
    path = user.paths[lang]
    level = user.level()
    move = Move(choice=choice, correct=run.word == choice, review=run.word in user.missed)
    run.total += 1
    move.xp = user.mark(run.word, move.correct)
    run.xp += move.xp
    if move.correct:
        run.correct += 1
        run.combo += 1
        run.best = max(run.best, run.combo)
        move.crit = run.combo % 3 == 0
        move.damage = (50 if level >= 4 else 40) if move.crit else 20
        run.foe = max(0, run.foe - move.damage)
        if move.review:
            move.heal = min(20, (120 if level >= 5 else 100) - run.hp)
            run.hp += move.heal
    else:
        run.combo = 0
        if level >= 2 and not run.shield_used:
            run.shield_used = move.blocked = True
        else:
            move.damage = STAGES[run.stage][1]
            run.hp = max(0, run.hp - move.damage)
        if run.word not in run.errors:
            run.errors.append(run.word)
        run.waiting.append(Retry(word=run.word, due=run.total + 2, kind=run.kind))
    if not run.foe or not run.hp:
        run.result = "win" if not run.foe else "loss"
        if not run.foe:
            if run.stage not in path.best:
                run.bonus = 20
                user.xp += run.bonus
                run.xp += run.bonus
            path.best[run.stage] = min(path.best.get(run.stage, run.total), run.total)
        user.record(Record(lang=lang, mode="quest", stage=run.stage, win=not run.foe, right=run.correct,
                           total=run.total, streak=run.best, xp=run.xp))
    move.level_up = user.level() > level
    if level < 5 <= user.level():
        run.hp += 20
    run.move = move
