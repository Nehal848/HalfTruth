"""Deterministic Coordinator environment engine (power, heat, vents, lockout, override).

Contract: every function in this module is pure and deterministic from stored state,
`ENV_CONFIG[difficulty]`, and explicit millisecond timestamps (`now_ms` / `started_at`, `now`).
No DB I/O, no Redis, no randomness at runtime, and input dicts are never mutated.
"""

import copy
import math
import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from django.conf import settings

from apps.game.puzzles.base import InvalidPayload, RuleError

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def dt_to_ms(dt: datetime) -> int:
    """Convert timezone-aware datetime to exact integer UTC epoch milliseconds."""
    utc_dt = dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return int((utc_dt - _EPOCH) // timedelta(milliseconds=1))


def ms_to_dt(ms: int | None) -> datetime | None:
    """Convert integer UTC epoch milliseconds to an exact timezone-aware UTC datetime."""
    if ms is None:
        return None
    val = int(ms)
    return _EPOCH + timedelta(milliseconds=val)


MAX_SETTLE_ITERATIONS = 50
ALLOWED_COMMS_MIN = 20
ALLOWED_COMMS_MAX = 80
ALLOWED_COMMS_STEP = 5
VENT_IDS = (1, 2, 3)

EnvironmentEvaluator = Callable[
    [dict[str, Any], datetime | None, datetime | None],
    dict[str, Any],
]

_EVALUATORS: list[EnvironmentEvaluator] = []


def register_evaluator(fn: EnvironmentEvaluator) -> EnvironmentEvaluator:
    """Register a custom environment evaluator (primarily for Phase 5 compatibility/tests)."""
    if fn not in _EVALUATORS:
        _EVALUATORS.append(fn)
    return fn


def unregister_evaluator(fn: EnvironmentEvaluator) -> None:
    """Remove a previously registered evaluator (for test teardown)."""
    if fn in _EVALUATORS:
        _EVALUATORS.remove(fn)


def get_env_config(difficulty: str) -> dict[str, Any]:
    """Return configured environment parameters for `difficulty`."""
    if difficulty not in settings.ENV_CONFIG:
        raise ValueError(f"Unsupported difficulty for environment: {difficulty}")
    return dict(settings.ENV_CONFIG[difficulty])


def init_environment(rng: random.Random, config: dict[str, Any]) -> dict[str, Any]:
    """Build initial 4P environment state (50/50 power, vents closed, at_ms=0 until start)."""
    _ = rng
    return {
        "power": {"comms": 50, "vault": 50},
        "heat": {"value": float(config["heat_start"]), "at_ms": 0},
        "vents": [{"id": vid, "open": False, "cooldown_until_ms": None} for vid in VENT_IDS],
        "lockout_until_ms": None,
        "override": {"available": True},
        "next_event_ms": None,
    }


def rate_per_s(env: dict[str, Any], config: dict[str, Any]) -> float:
    """Return continuous heat change per second given vault power and open vents."""
    vault = float(env["power"]["vault"])
    open_vents = sum(1 for v in env["vents"] if v.get("open"))
    return (
        float(config["base_rate"])
        + float(config["vault_rate"]) * (vault / 100.0)
        - float(config["vent_cooling"]) * open_vents
    )


def heat_at(env: dict[str, Any], config: dict[str, Any], t_ms: int) -> float:
    """Compute piecewise linear heat at `t_ms`, clamped to [0, overheat_at]."""
    heat = env["heat"]
    at_ms = int(heat["at_ms"])
    overheat_at = float(config["overheat_at"])
    val = float(heat["value"])
    if t_ms <= at_ms:
        return max(0.0, min(overheat_at, val))
    rate = rate_per_s(env, config)
    raw = val + rate * (t_ms - at_ms) / 1000.0
    return max(0.0, min(overheat_at, raw))


def _next_overheat_ms(env: dict[str, Any], config: dict[str, Any]) -> int | None:
    """Return exact integer millisecond when heat reaches `overheat_at`, or None if non-rising."""
    overheat_at = float(config["overheat_at"])
    h = float(env["heat"]["value"])
    at_ms = int(env["heat"]["at_ms"])
    if h >= overheat_at:
        return at_ms
    rate = rate_per_s(env, config)
    if rate <= 0.0:
        return None
    delta_ms = ((overheat_at - h) / rate) * 1000.0
    return at_ms + max(1, math.ceil(round(delta_ms, 6)))


def next_event_ms(env: dict[str, Any], config: dict[str, Any]) -> int | None:
    """Return earliest future overheat or lockout-end timestamp in epoch ms, or None."""
    candidates: list[int] = []
    lockout = env.get("lockout_until_ms")
    if lockout is not None:
        candidates.append(int(lockout))
    overheat = _next_overheat_ms(env, config)
    if overheat is not None:
        candidates.append(overheat)
    return min(candidates) if candidates else None


def is_locked_out(env: dict[str, Any], now_ms: int) -> bool:
    """Return True if a thermal lockout is currently active at `now_ms`."""
    lockout = env.get("lockout_until_ms")
    return lockout is not None and now_ms < int(lockout)


def settle(
    state: dict[str, Any],
    config: dict[str, Any],
    now_ms: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Chronologically settle all pending lockout_end & overheat events up to `now_ms`.

    Pure and idempotent: never mutates `state`, and leaves `heat.at_ms` unchanged when
    no environment event fires so multi-step settling matches single-step settling.
    """
    new_state = copy.deepcopy(state)
    env = new_state.get("environment")
    if env is None:
        return new_state, []

    max_strikes = int(new_state.get("max_strikes", 3))
    if int(new_state.get("strikes", 0)) >= max_strikes:
        env["next_event_ms"] = None
        return new_state, []

    events: list[dict[str, Any]] = []
    reset_to = float(config["reset_to"])
    lockout_ms = int(round(float(config["lockout_s"]) * 1000))

    for _ in range(MAX_SETTLE_ITERATIONS):
        candidates: list[tuple[int, int, str]] = []
        lockout = env.get("lockout_until_ms")
        if lockout is not None and int(lockout) <= now_ms:
            candidates.append((int(lockout), 0, "lockout_end"))
        overheat_ms = _next_overheat_ms(env, config)
        if overheat_ms is not None and overheat_ms <= now_ms:
            candidates.append((overheat_ms, 1, "overheat"))

        if not candidates:
            break

        t_ev, _, kind = min(candidates)
        if kind == "lockout_end":
            env["lockout_until_ms"] = None
            events.append({"type": "env_lockout_end", "at_ms": int(t_ev)})
        else:
            new_state["strikes"] = int(new_state.get("strikes", 0)) + 1
            new_lockout_until = int(t_ev) + lockout_ms
            env["heat"] = {"value": reset_to, "at_ms": int(t_ev)}
            env["lockout_until_ms"] = new_lockout_until
            events.append(
                {
                    "type": "env_overheat",
                    "at_ms": int(t_ev),
                    "strikes": new_state["strikes"],
                    "reset_to": reset_to,
                    "lockout_until_ms": new_lockout_until,
                }
            )
            if new_state["strikes"] >= max_strikes:
                break

    if int(new_state.get("strikes", 0)) >= max_strikes:
        env["next_event_ms"] = None
    else:
        env["next_event_ms"] = next_event_ms(env, config)
    return new_state, events


def set_power(
    state: dict[str, Any],
    comms: Any,
    config: dict[str, Any],
    now_ms: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Set comms/vault split (comms in [20, 80] step 5) after settling heat to `now_ms`."""
    if (
        isinstance(comms, bool)
        or not isinstance(comms, int)
        or comms < ALLOWED_COMMS_MIN
        or comms > ALLOWED_COMMS_MAX
        or comms % ALLOWED_COMMS_STEP != 0
    ):
        raise InvalidPayload("'comms' must be an integer in [20, 80] in steps of 5.")

    new_state = copy.deepcopy(state)
    env = new_state["environment"]
    current_heat = heat_at(env, config, now_ms)
    env["heat"] = {"value": current_heat, "at_ms": int(now_ms)}
    vault = 100 - comms
    env["power"] = {"comms": comms, "vault": vault}
    env["next_event_ms"] = next_event_ms(env, config)
    return new_state, {"comms": comms, "vault": vault}


def toggle_vent(
    state: dict[str, Any],
    vent_id: Any,
    config: dict[str, Any],
    now_ms: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Open or close vent 1..3 respecting cooldown and max_open_vents after settling heat."""
    if isinstance(vent_id, bool) or not isinstance(vent_id, int) or vent_id not in VENT_IDS:
        raise InvalidPayload("'vent' must be 1, 2, or 3.")

    new_state = copy.deepcopy(state)
    env = new_state["environment"]
    target = next((v for v in env["vents"] if v["id"] == vent_id), None)
    if target is None:
        raise InvalidPayload(f"Unknown vent {vent_id}.")

    cd_until = target.get("cooldown_until_ms")
    if cd_until is not None and now_ms < int(cd_until):
        raise RuleError(
            "Vent is on cooldown.",
            code="vent_cooldown",
            feedback={"cooldown_remaining_ms": int(cd_until) - now_ms, "vent": vent_id},
        )

    opening = not bool(target["open"])
    open_count = sum(1 for v in env["vents"] if v.get("open"))
    max_open = int(config["max_open_vents"])
    if opening and open_count >= max_open:
        raise RuleError(
            f"At most {max_open} vents may be open simultaneously.",
            code="vent_limit",
            feedback={"max_open_vents": max_open},
        )

    current_heat = heat_at(env, config, now_ms)
    env["heat"] = {"value": current_heat, "at_ms": int(now_ms)}
    target["open"] = opening
    cooldown_ms = int(round(float(config["vent_cooldown_s"]) * 1000))
    target["cooldown_until_ms"] = int(now_ms) + cooldown_ms
    env["next_event_ms"] = next_event_ms(env, config)
    return new_state, {
        "vent": vent_id,
        "open": opening,
        "cooldown_until_ms": target["cooldown_until_ms"],
    }


def override(
    state: dict[str, Any],
    config: dict[str, Any],
    now_ms: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Engage one-time Dead-Man Override if available and heat is below safety threshold."""
    new_state = copy.deepcopy(state)
    env = new_state["environment"]
    if not env.get("override", {}).get("available", False):
        raise RuleError("Dead-Man Override has already been used.", code="override_used")

    current_heat = heat_at(env, config, now_ms)
    max_safe = float(config["override_max_heat_to_use"])
    if current_heat >= max_safe:
        raise RuleError(
            "Thermal load too high for Dead-Man Override.",
            code="override_unsafe",
        )

    override_heat = float(config["override_heat"])
    bonus_s = int(config["override_bonus_s"])
    env["override"]["available"] = False
    new_heat = max(0.0, current_heat + override_heat)
    env["heat"] = {"value": new_heat, "at_ms": int(now_ms)}
    env["next_event_ms"] = next_event_ms(env, config)
    return new_state, {"bonus_s": bonus_s, "heat_added": override_heat}


def add_activity_heat(
    state: dict[str, Any],
    config: dict[str, Any],
    now_ms: int,
    *,
    amount: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Add instant activity heat at `now_ms` after settling heat to `now_ms`."""
    new_state = copy.deepcopy(state)
    env = new_state["environment"]
    current_heat = heat_at(env, config, now_ms)
    delta = float(config["action_heat"]) if amount is None else float(amount)
    new_val = max(0.0, current_heat + delta)
    env["heat"] = {"value": new_val, "at_ms": int(now_ms)}
    env["next_event_ms"] = next_event_ms(env, config)
    return new_state, {"heat": new_val, "added": delta}


def compute_environment(
    state: dict[str, Any],
    started_at: datetime | None = None,
    now: datetime | None = None,
    *,
    include_secret_fields: bool = False,
) -> dict[str, Any]:
    """Compute display-ready 4P environment dict (returns {} or custom evaluator output in 3P)."""
    if "environment" not in state:
        if not _EVALUATORS:
            return {}
        result: dict[str, Any] = {}
        for fn in _EVALUATORS:
            data = fn(state, started_at, now)
            if data:
                result.update(data)
        return result

    difficulty = state.get("meta", {}).get("difficulty", "normal")
    config = get_env_config(difficulty)

    working = state
    raw_at_ms = int(state["environment"]["heat"]["at_ms"])
    started_ms = int(started_at.timestamp() * 1000) if started_at is not None else 0
    if raw_at_ms == 0 and started_ms > 0:
        working = copy.deepcopy(state)
        working["environment"]["heat"]["at_ms"] = started_ms

    if now is not None:
        now_ms = int(now.timestamp() * 1000)
    elif started_at is not None:
        now_ms = started_ms
    else:
        now_ms = int(working["environment"]["heat"]["at_ms"])

    settled, _ = settle(working, config, now_ms)
    env = settled["environment"]
    power = env["power"]
    vault = int(power["vault"])
    comms = int(power["comms"])
    current_heat = round(heat_at(env, config, now_ms), 2)
    current_rate = round(rate_per_s(env, config), 4)

    secrets_block = state.get("secrets", {})
    thresholds = secrets_block.get("env_thresholds", {})
    auth_reveal_vault = int(thresholds.get("auth_reveal_vault", 75))
    auth_code_secret = secrets_block.get("auth_code")
    auth_locked = vault < auth_reveal_vault

    if include_secret_fields:
        visible_auth_code = auth_code_secret
    else:
        visible_auth_code = None if auth_locked else auth_code_secret

    vents_view = []
    for v in env["vents"]:
        cd = v.get("cooldown_until_ms")
        active_cd = cd if (cd is not None and int(cd) > now_ms) else None
        vents_view.append(
            {
                "id": v["id"],
                "open": bool(v["open"]),
                "cooldown_until_ms": active_cd,
            }
        )

    out: dict[str, Any] = {
        "power": {"comms": comms, "vault": vault},
        "heat": {
            "value": current_heat,
            "rate_per_s": current_rate,
            "at_ms": now_ms,
        },
        "vents": vents_view,
        "lockout_until_ms": env.get("lockout_until_ms"),
        "override": {"available": bool(env.get("override", {}).get("available", False))},
        "auth_code": visible_auth_code,
        "auth_locked": auth_locked,
        "max_open_vents": int(config["max_open_vents"]),
        "server_t": now_ms,
    }
    if include_secret_fields:
        out["thresholds"] = copy.deepcopy(thresholds)
    return out
