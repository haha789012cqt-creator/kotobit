"""FSRS-5 memory model with deterministic intervals at 90% retention."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from math import exp
from typing import TypedDict

NEW, LEARNING, REVIEW, RELEARNING = range(4)
MASTERED_STABILITY_DAYS = 21
AGAIN, HARD, GOOD, EASY = range(1, 5)
WEIGHTS = (
    0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046,
    1.54575, 0.1192, 1.01925, 1.9395, 0.11, 0.29605, 2.2698, 0.2315,
    2.9898, 0.51655, 0.6621,
)
DECAY = -0.5
FACTOR = 0.9 ** (1 / DECAY) - 1
DESIRED_RETENTION = 0.9
MIN_STABILITY = 0.01
MAX_INTERVAL = 36500


class ReviewResult(TypedDict):
    state: int
    stability: float
    difficulty: float
    reps: int
    lapses: int
    last_review_at: str
    due_at: str
    interval_days: float


def _initial_difficulty(rating: int) -> float:
    return WEIGHTS[4] - exp(WEIGHTS[5] * (rating - 1)) + 1


def _clamp_difficulty(value: float) -> float:
    return min(10.0, max(1.0, value))


def _next_difficulty(difficulty: float, rating: int) -> float:
    delta = -WEIGHTS[6] * (rating - GOOD)
    damped = difficulty + delta * (10 - difficulty) / 9
    return _clamp_difficulty(WEIGHTS[7] * _initial_difficulty(EASY) + (1 - WEIGHTS[7]) * damped)


def _next_stability(stability: float, difficulty: float, elapsed_days: int, rating: int) -> float:
    if elapsed_days == 0:
        return max(MIN_STABILITY, stability * exp(WEIGHTS[17] * (rating - GOOD + WEIGHTS[18])))

    recall = (1 + FACTOR * elapsed_days / stability) ** DECAY
    if rating == AGAIN:
        forgotten = (WEIGHTS[11] * difficulty ** -WEIGHTS[12]
                     * ((stability + 1) ** WEIGHTS[13] - 1) * exp(WEIGHTS[14] * (1 - recall)))
        return max(MIN_STABILITY, min(forgotten, stability / exp(WEIGHTS[17] * WEIGHTS[18])))

    modifier = WEIGHTS[15] if rating == HARD else WEIGHTS[16] if rating == EASY else 1.0
    gain = (exp(WEIGHTS[8]) * (11 - difficulty) * stability ** -WEIGHTS[9]
            * (exp(WEIGHTS[10] * (1 - recall)) - 1) * modifier)
    return stability * (1 + gain)


def schedule_review(state_dict: Mapping[str, object], rating: int, now_utc: datetime) -> ReviewResult:
    """Advance one card. Learning and relearning use a single 10-minute step."""
    if rating not in (AGAIN, HARD, GOOD, EASY):
        raise ValueError("Rating must be 1–4")
    if now_utc.tzinfo is None:
        raise ValueError("now_utc must be timezone-aware")
    now = now_utc.astimezone(UTC)
    prior_state = state_dict.get("state", NEW)
    if prior_state not in (NEW, LEARNING, REVIEW, RELEARNING):
        raise ValueError("Invalid card state")

    if prior_state == NEW:
        stability = WEIGHTS[rating - 1]
        difficulty = _clamp_difficulty(_initial_difficulty(rating))
    else:
        previous = state_dict.get("last_review_at")
        if isinstance(previous, str):
            previous = datetime.fromisoformat(previous)
        elapsed = max(0, (now - previous).days) if isinstance(previous, datetime) else 0
        old_stability = max(MIN_STABILITY, float(str(state_dict.get("stability", MIN_STABILITY))))
        old_difficulty = _clamp_difficulty(float(str(state_dict.get("difficulty", 5))))
        stability = _next_stability(old_stability, old_difficulty, elapsed, rating)
        difficulty = _next_difficulty(old_difficulty, rating)

    lapsed = prior_state == REVIEW and rating == AGAIN
    if rating == AGAIN or (rating == HARD and prior_state != REVIEW):
        next_state = RELEARNING if lapsed or prior_state == RELEARNING else LEARNING
        interval = timedelta(minutes=10 if rating == AGAIN else 15)
    else:
        next_state = REVIEW
        target = stability / FACTOR * (DESIRED_RETENTION ** (1 / DECAY) - 1)
        interval = timedelta(days=min(MAX_INTERVAL, max(1, round(target))))

    return ReviewResult(
        state=next_state, stability=stability, difficulty=difficulty,
        reps=int(str(state_dict.get("reps", 0))) + 1,
        lapses=int(str(state_dict.get("lapses", 0))) + int(lapsed),
        last_review_at=now.isoformat(timespec="microseconds"),
        due_at=(now + interval).isoformat(timespec="microseconds"),
        interval_days=interval / timedelta(days=1),
    )


def preview_intervals(state_dict: Mapping[str, object], now_utc: datetime) -> dict[int, str]:
    previews = {}
    for rating in (AGAIN, HARD, GOOD, EASY):
        days = schedule_review(state_dict, rating, now_utc)["interval_days"]
        previews[rating] = f"{round(days * 1440)}m" if days < 1 else f"{int(days)}d"
    return previews
