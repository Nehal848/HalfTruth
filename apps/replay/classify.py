"""Single source of truth for replay event classification and human summaries."""

from typing import Any

CLASS_INPUT = "input"
CLASS_DERIVED = "derived"
CLASS_RECORDED = "recorded"

DERIVED_ACTIONS = frozenset({"env_overheat", "env_lockout_end"})
RECORDED_ACTIONS = frozenset(
    {
        "game_started",
        "deadline_extended",
        "deadline_shortened",
        "game_ended",
        "game_expired",
    }
)

ACTION_ALIAS_MAP = {
    "power_set": "set_power",
    "vent_toggled": "toggle_vent",
    "override_used": "override",
}


def classify_event(action_type: str) -> str:
    """Classify a GameEventLog action_type into 'input', 'derived', or 'recorded'."""
    if action_type in DERIVED_ACTIONS:
        return CLASS_DERIVED
    if action_type in RECORDED_ACTIONS:
        return CLASS_RECORDED
    return CLASS_INPUT


def canonical_action_name(action_type: str) -> str:
    """Map logged 4P event names back to rules.apply action names."""
    return ACTION_ALIAS_MAP.get(action_type, action_type)


def event_summary(
    role: str,
    action_type: str,
    payload: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
) -> str:
    """Build a concise human-readable description for a replay/judge event."""
    p = payload or {}
    r = result or {}
    if action_type == "cut_wire":
        return f"cut wire #{p.get('wire_id')} -> {r.get('result', '')}".strip()
    if action_type == "enter_otp":
        return f"entered OTP {p.get('code')} -> {r.get('result', '')}".strip()
    if action_type == "enter_auth":
        return f"entered Auth {p.get('code')} -> {r.get('result', '')}".strip()
    if action_type in ("power_set", "set_power"):
        comms = p.get("comms", r.get("comms"))
        vault = (100 - int(comms)) if comms is not None else p.get("vault")
        return f"power {comms}/{vault}"
    if action_type in ("vent_toggled", "toggle_vent"):
        is_open = r.get("open", p.get("open"))
        verb = "opened" if is_open else "closed"
        return f"vent #{p.get('vent')} {verb}"
    if action_type in ("override_used", "override"):
        bonus = r.get("applied_s", p.get("bonus_s", "?"))
        return f"override engaged (+{bonus}s)"
    if action_type == "env_overheat":
        return f"OVERHEAT strike #{p.get('strikes', '?')} -> reset {p.get('reset_to', '?')}"
    if action_type == "env_lockout_end":
        return "thermal lockout cleared"
    if action_type == "terminal_cmd":
        return f"cmd '{p.get('cmd')}'"
    if action_type in ("answer_quiz", "round_submit"):
        return f"gate {r.get('round', '?')}/{r.get('total_rounds', '?')} -> {r.get('result', '')}".strip()
    if action_type == "round_interact":
        return f"interact ({p.get('kind', '')}) -> {r.get('result', '')}".strip()
    if action_type == "review_token":
        return "used review token"
    if action_type == "time_bank":
        return "time bank (+10s)"
    if action_type == "sync_bonus":
        return f"sync bonus ({p.get('choice', '')})"
    if action_type == "rescue_start":
        return "system rescue: started challenge"
    if action_type == "rescue_inspect":
        return f"rescue cmd '{p.get('command', '')}'"
    if action_type == "rescue_connect":
        return "updated interactive workspace"
    if action_type == "rescue_submit":
        ch = r.get("challenge_number", "?")
        tot = r.get("total_challenges", "?")
        res = "solved" if r.get("correct") else "strike"
        return f"challenge {ch}/{tot} -> {res}"
    if action_type == "rescue_hint":
        return f"rescue hint #{r.get('level', '?')}"
    if action_type == "rescue_support":
        return f"coordinator support ({p.get('kind', 'stabilize')})"
    if action_type == "game_started":
        return f"game started ({p.get('mode', '?')}/{p.get('difficulty', '?')})"
    if action_type == "game_ended":
        return f"ended: {p.get('result', '?')} ({p.get('reason', '?')})"
    if action_type == "deadline_extended":
        delta_s = int(p["delta_ms"]) // 1000 if "delta_ms" in p else int(p.get("seconds", 0))
        return f"extended +{delta_s}s ({p.get('reason', '')})"
    if action_type == "deadline_shortened":
        delta_s = int(p["delta_ms"]) // 1000 if "delta_ms" in p else -int(p.get("seconds", 0))
        return f"shortened {delta_s}s ({p.get('reason', '')})"
    who = role or "system"
    return f"{who}: {action_type}"
