"""Account-owned arcade progress. A revision covers both languages and every game."""
import hashlib
import random
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..arcade import LEVELS, STAGES, Battle, Card, Mode, Profile, Record, answer, catalog, conflict, question, stage_cards
from ..auth import User, require_permission
from ..schemas import Lang
from . import Db

router = APIRouter(prefix="/arcade", tags=["arcade"])
Reader = Annotated[User, Depends(require_permission("vocab.read"))]


class Choice(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    word: int = Field(gt=0)
    choice: int = Field(ge=0)


class Action(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    expected_user_id: int = Field(gt=0)
    revision: int = Field(ge=0)
    request_id: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    lang: Lang
    action: Literal["stage", "next", "answer", "hint", "potion", "goal", "practice"]
    stage: int | None = Field(default=None, ge=0, lt=len(STAGES))
    goal: Literal[3, 5, 8, 12] | None = None
    mode: Mode | None = None
    choice: int | None = Field(default=None, gt=0)
    answers: list[Choice] = Field(default_factory=list, max_length=200)


class Snapshot(BaseModel):
    revision: int
    profile: Profile


class Library(Snapshot):
    cards: list[Card]
    levels: tuple[int, ...]
    groups: dict[Lang, list[list[int]]]
    enemies: list[tuple[int, int]]


def _owner(user: User, expected: int | None) -> None:
    if expected is not None and user.id != expected:
        raise HTTPException(409, "Practice account changed")


def _snapshot(conn: Db, user: User) -> tuple[Snapshot, str]:
    row = conn.execute("SELECT revision, data, receipt FROM user_arcade WHERE user_id=?", (user.id,)).fetchone()
    profile = Profile.model_validate_json(row["data"]) if row else Profile()
    profile.today(datetime.now(UTC))
    return Snapshot(revision=row["revision"] if row else 0, profile=profile), row["receipt"] if row else ""


@router.get("")
def library(conn: Db, user: Reader, expected_user_id: int | None = None) -> Library:
    _owner(user, expected_user_id)
    conn.execute("BEGIN")
    current, _ = _snapshot(conn, user)
    cards = catalog(conn, user.personal_deck_id)
    return Library(revision=current.revision, profile=current.profile, levels=LEVELS, cards=list(cards.values()),
                   groups={lang: stage_cards(cards, lang) for lang in ("ja", "en")},
                   enemies=[(hp, damage) for hp, damage, *_ in STAGES])


def _practice(profile: Profile, cmd: Action, cards: dict[int, Card]) -> None:
    # Fast games run on the device clock. Re-evaluate each pick when recording a completed round.
    if not cmd.mode or not cmd.answers:
        raise HTTPException(422, "缺少练习答卷。")
    start = profile.xp
    streak = best = right = 0
    for pick in cmd.answers:
        if pick.word not in cards or (pick.choice and pick.choice not in cards):
            conflict()
        correct = pick.word == pick.choice
        profile.mark(pick.word, correct)
        right += int(correct)
        streak = streak + 1 if correct else 0
        best = max(best, streak)
    profile.record(Record(mode=cmd.mode, lang=cmd.lang, right=right, total=len(cmd.answers),
                          xp=profile.xp - start, streak=best))


def _apply(profile: Profile, cmd: Action, cards: dict[int, Card]) -> None:
    if cmd.action == "goal" and cmd.goal:
        profile.goal = cmd.goal
        return
    if cmd.action == "practice":
        _practice(profile, cmd, cards)
        return
    path = profile.paths[cmd.lang]
    run = path.runs.get(path.current)
    if cmd.action == "stage" and cmd.stage is not None:
        n = cmd.stage
        group = stage_cards(cards, cmd.lang)[n]
        if not group or (n and n - 1 not in path.best):
            conflict()
        path.current = n
        saved = path.runs.get(n)
        if not saved or saved.finished or not all(key in cards for key in saved.options):
            hp = 120 if profile.level() >= 5 else 100
            run = Battle(stage=n, foe=STAGES[n][0], hp=hp, queue=group)
            question(run, cards)
            path.runs[n] = run
        return
    if not run or run.finished or not all(key in cards for key in run.options):
        conflict()
    if cmd.action == "answer" and cmd.choice:
        answer(profile, run, cmd.lang, cmd.choice)
    elif cmd.action == "next" and run.move:
        if run.result:
            run.finished = True
        else:
            question(run, cards)
    elif cmd.action == "hint" and not run.move and not run.hint_used:
        run.hint_used = True
        run.hidden = random.sample([key for key in run.options if key != run.word], 2)
    elif cmd.action == "potion" and not run.move and not run.potion_used and profile.level() >= 3:
        maximum = 120 if profile.level() >= 5 else 100
        if run.hp >= maximum:
            conflict()
        run.potion_used = True
        run.hp = min(maximum, run.hp + 40)
    else:
        conflict()


@router.post("")
def play(cmd: Action, conn: Db, user: Reader) -> Snapshot:
    _owner(user, cmd.expected_user_id)
    signature = hashlib.sha256(cmd.model_dump_json().encode()).hexdigest()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        current, previous = _snapshot(conn, user)
        if previous == signature:
            return current
        if current.revision != cmd.revision:
            conflict()
        cards = {k: card for k, card in catalog(conn, user.personal_deck_id).items() if card.lang == cmd.lang}
        _apply(current.profile, cmd, cards)
        current.revision += 1
        conn.execute("""INSERT INTO user_arcade(user_id,revision,data,receipt) VALUES (?,?,?,?)
                        ON CONFLICT(user_id) DO UPDATE SET revision=excluded.revision, data=excluded.data,
                        receipt=excluded.receipt""", (user.id, current.revision, current.profile.model_dump_json(), signature))
    return current
