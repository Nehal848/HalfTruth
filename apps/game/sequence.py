"""Sequential item schedule controller for Education Mode."""

from __future__ import annotations

import math
from typing import Any

from django.conf import settings


def build_schedule(rounds: int) -> list[str]:
    """Return the fixed Education item order: Wires -> first half Qs -> OTP -> rest Qs."""
    before_otp = math.ceil(rounds / 2)
    return (
        ["wires"]
        + [f"quiz:{i}" for i in range(before_otp)]
        + ["otp"]
        + [f"quiz:{i}" for i in range(before_otp, rounds)]
    )


def build_sequence_state(rounds: int) -> dict[str, Any]:
    """Initialize the sequential controller state for an Education match."""
    schedule = build_schedule(rounds)
    return {
        "schedule": schedule,
        "index": 0,
        "items": {item: ("active" if i == 0 else "locked") for i, item in enumerate(schedule)},
        "round_expires_at_ms": None,
    }


def active_item(state: dict[str, Any]) -> str | None:
    """Return the currently active item key (e.g. 'wires', 'quiz:0', 'otp') or None."""
    seq = state.get("sequence")
    if not isinstance(seq, dict):
        return None
    schedule = seq.get("schedule", [])
    idx = int(seq.get("index", 0))
    if 0 <= idx < len(schedule):
        return str(schedule[idx])
    return None


def advance_sequence(
    state: dict[str, Any],
    *,
    resolved_status: str = "solved",
    now_ms: int = 0,
    difficulty: str = "normal",
) -> str | None:
    """Mark the current item as `resolved_status`, open the next item, and return its key."""
    seq = state.get("sequence")
    if not isinstance(seq, dict):
        return None
    schedule = seq.get("schedule", [])
    idx = int(seq.get("index", 0))
    if 0 <= idx < len(schedule):
        seq["items"][schedule[idx]] = resolved_status

    next_idx = idx + 1
    seq["index"] = next_idx
    if next_idx >= len(schedule):
        seq["round_expires_at_ms"] = None
        return None

    next_key = str(schedule[next_idx])
    seq["items"][next_key] = "active"
    if next_key.startswith("quiz:"):
        round_idx = int(next_key.split(":", 1)[1])
        quiz = state.get("puzzles", {}).get("quiz", {})
        quiz["current_round"] = round_idx
        quiz["wrong_in_round"] = 0
        quiz["eliminated_options"] = []
        quiz["hint_used_round"] = False
        quiz["review_used_round"] = False
        budget_s = int(settings.HT_QUIZ_BUDGET.get(difficulty, 60))
        seq["round_expires_at_ms"] = now_ms + budget_s * 1000
    else:
        seq["round_expires_at_ms"] = None

    return next_key
