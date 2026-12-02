"""Event tagging and timeline offset helpers shared across Spectator and Replay."""

from datetime import datetime
from typing import Any

from apps.game.models import GameEventLog

SYSTEM_ACTIONS = frozenset(
    {
        "game_started",
        "game_ended",
        "game_expired",
        "deadline_extended",
        "deadline_shortened",
    }
)
ENV_ACTIONS = frozenset(
    {
        "power_set",
        "vent_toggled",
        "override_used",
        "env_overheat",
        "env_lockout_end",
        "set_power",
        "toggle_vent",
        "override",
    }
)


def derive_event_tag(
    action_type: str,
    payload: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> str:
    """Classify an event into: env, strike, solve, reveal, system, or action."""
    if action_type in ENV_ACTIONS:
        return "env"
    if action_type in SYSTEM_ACTIONS:
        return "system"
    payload_dict = payload or {}
    result_dict = result or {}
    if action_type == "terminal_cmd" and payload_dict.get("cmd") in ("diag", "scan"):
        return "reveal"
    outcome = result_dict.get("result")
    if outcome in ("wrong", "rejected"):
        return "strike"
    if outcome in ("disarmed", "accepted"):
        return "solve"
    return "action"


def compute_event_t_ms(
    created_at: datetime | None,
    started_at: datetime | None,
) -> int:
    """Return non-negative milliseconds elapsed since session started_at."""
    if created_at is None or started_at is None:
        return 0
    return max(0, int((created_at - started_at).total_seconds() * 1000))


def serialize_judge_event(
    event: GameEventLog,
    started_at: datetime | None,
) -> dict[str, Any]:
    """Serialize a GameEventLog row for the judge feed with tag and t_ms."""
    raw_at_ms = getattr(event, "at_ms", None)
    t_ms = (
        int(raw_at_ms)
        if raw_at_ms is not None
        else compute_event_t_ms(event.created_at, started_at)
    )
    return {
        "seq": event.seq,
        "role": event.role,
        "action_type": event.action_type,
        "payload": event.payload,
        "result": event.result,
        "created_at": event.created_at.isoformat() if event.created_at else "",
        "t_ms": t_ms,
        "tag": derive_event_tag(event.action_type, event.payload, event.result),
    }
