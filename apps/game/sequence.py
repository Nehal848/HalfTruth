"""Sequential item schedule controller for Education Expedition Mode."""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.game.education_rounds import FORMAT_MULTIPLIERS


def build_schedule(rounds: int) -> list[str]:
    """Return the Education schedule interleaving Wires and OTP around quiz gates:
    First f = ceil(R/3) quiz gates -> wires -> next f quiz gates -> otp -> remaining.
    """
    if rounds <= 0:
        return []
    f = (rounds + 2) // 3
    first = [f"quiz:{i}" for i in range(min(f, rounds))]
    second = [f"quiz:{i}" for i in range(f, min(2 * f, rounds))]
    rest = [f"quiz:{i}" for i in range(2 * f, rounds)]
    return [*first, "wires", *second, "otp", *rest]


def _gate_budget_seconds(
    card: dict[str, Any] | None,
    *,
    difficulty: str = "normal",
    relaxed: bool = False,
) -> int:
    base_s = int(settings.HT_QUIZ_BUDGET.get(difficulty, 60))
    fmt = str((card or {}).get("format") or "split_question")
    mult = float(FORMAT_MULTIPLIERS.get(fmt, 1.0))
    if card and card.get("is_final_gate"):
        mult *= 1.25
    if relaxed:
        mult *= 2.0
    return max(20, int(round(base_s * mult)))


def build_sequence_state(
    rounds: int,
    difficulty: str = "normal",
    now_ms: int = 0,
    *,
    cards: list[dict[str, Any]] | None = None,
    relaxed: bool = False,
) -> dict[str, Any]:
    """Initialize the sequential controller state for an Education match."""
    schedule = build_schedule(rounds)
    first_card = cards[0] if cards and len(cards) > 0 else None
    budget_s = _gate_budget_seconds(first_card, difficulty=difficulty, relaxed=relaxed)
    return {
        "schedule": schedule,
        "index": 0,
        "items": {item: ("active" if i == 0 else "locked") for i, item in enumerate(schedule)},
        "round_expires_at_ms": (now_ms + budget_s * 1000) if schedule else None,
    }


def active_item(state: dict[str, Any]) -> str | None:
    """Return the currently active item key (e.g. 'quiz:0') or None."""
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
        quiz["locked_pairs"] = {}
        quiz["pair_tries_left"] = 3
        quiz["chain_right_count"] = None
        quiz["hint_used_round"] = False
        quiz["hint_level_round"] = 0
        quiz["unlocked_hints_round"] = []
        quiz["review_used_round"] = False
        quiz["double_down_round"] = False
        quiz["beat"] = "briefing"
        cards = quiz.get("secrets", {}).get("questions", [])
        next_card = cards[round_idx] if 0 <= round_idx < len(cards) else None
        budget_s = _gate_budget_seconds(
            next_card,
            difficulty=difficulty,
            relaxed=bool(quiz.get("relaxed", False)),
        )
        seq["round_expires_at_ms"] = now_ms + budget_s * 1000
    else:
        seq["round_expires_at_ms"] = None

    return next_key
