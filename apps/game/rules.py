"""Game rules engine routing player and coordinator actions with 4P environment gating."""

import copy
import secrets
from typing import Any

import apps.game.puzzles  # noqa: F401  # ensure built-in puzzles are registered
from apps.game import environment
from apps.game.puzzles import registry
from apps.game.puzzles.base import (
    ActionContext,
    InvalidPayload,
    NotAllowed,
    RuleError,
    UnknownAction,
)

__all__ = [
    "ActionContext",
    "InvalidPayload",
    "NotAllowed",
    "RuleError",
    "UnknownAction",
    "apply",
    "can_perform",
    "check_outcome",
    "prepare",
    "validate_payload",
]

COORDINATOR_ACTIONS = frozenset({"set_power", "toggle_vent", "override"})
FOUR_P_ONLY_ACTIONS = frozenset({"set_power", "toggle_vent", "override", "enter_auth"})


def _resolve_ctx(state: dict[str, Any], ctx: ActionContext | None) -> ActionContext:
    if ctx is not None:
        return ctx
    meta = state.get("meta", {})
    mode = meta.get("mode", "3P")
    difficulty = meta.get("difficulty", "normal")
    started_ms = int(state.get("environment", {}).get("heat", {}).get("at_ms", 0))
    return ActionContext(
        now_ms=started_ms,
        started_ms=started_ms,
        mode=mode,
        difficulty=difficulty,
    )


def prepare(
    state: dict[str, Any],
    ctx: ActionContext | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Advance environment state up to `ctx.now_ms` for 4P; leave 3P untouched."""
    resolved = _resolve_ctx(state, ctx)
    if resolved.mode != "4P" or "environment" not in state:
        return state, []
    config = environment.get_env_config(resolved.difficulty)
    return environment.settle(state, config, resolved.now_ms)


def _check_4p_gate(
    role: str,
    action: str,
    payload: dict[str, Any] | None,
    state: dict[str, Any],
    ctx: ActionContext,
) -> None:
    """Enforce 4P lockout, subsystem power thresholds, and auth gating before mutation."""
    if ctx.mode != "4P" or "environment" not in state or role not in ("hacker", "agent"):
        return

    env = state["environment"]
    lockout_until = env.get("lockout_until_ms")
    if lockout_until is not None and ctx.now_ms < int(lockout_until):
        raise RuleError(
            "System locked due to thermal overheat.",
            code="system_locked",
            feedback={"lockout_remaining_ms": int(lockout_until) - ctx.now_ms},
        )

    thresholds = state.get("secrets", {}).get("env_thresholds", {})
    power = env["power"]

    if action in ("enter_auth", "enter_otp"):
        req_vault = int(thresholds.get("otp_vault", 0))
        if int(power["vault"]) < req_vault:
            raise RuleError(
                "Insufficient vault power.",
                code="insufficient_power",
                feedback={"subsystem": "vault"},
            )

    if action == "enter_otp":
        auth_status = state.get("puzzles", {}).get("otp", {}).get("auth", {}).get("status")
        if auth_status != "ok":
            raise RuleError(
                "Agent authorization is required before submitting OTP.",
                code="auth_required",
            )

    if action == "terminal_cmd" and isinstance(payload, dict):
        cmd = payload.get("cmd")
        if cmd in ("diag", "scan"):
            req_comms = int(thresholds.get("hacker_terminal_comms", 0))
            if int(power["comms"]) < req_comms:
                raise RuleError(
                    "Insufficient comms power.",
                    code="insufficient_power",
                    feedback={"subsystem": "comms"},
                )


def can_perform(
    role: str,
    action: str,
    state: dict[str, Any],
    *,
    ctx: ActionContext | None = None,
) -> bool:
    """Return True if `role` is permitted to perform `action` in `state`.

    Raises UnknownAction if unregistered (or 4P-only action used in 3P).
    Raises typed RuleError on 4P lockout / vault power / auth_required gates.
    """
    resolved = _resolve_ctx(state, ctx)
    if action in FOUR_P_ONLY_ACTIONS and resolved.mode != "4P":
        raise UnknownAction(f"Unknown action: '{action}'.")

    if action in COORDINATOR_ACTIONS:
        if role != "coordinator":
            return False
        return "environment" in state

    puzzle = registry.get_for_action(action)
    allowed_roles = puzzle.actions.get(action, ())
    if role not in allowed_roles:
        return False

    if action != "terminal_cmd":
        pstate = state.get("puzzles", {}).get(puzzle.key)
        if pstate is None or pstate.get("status") == "solved":
            return False
        if action == "enter_auth" and pstate.get("auth", {}).get("status") == "ok":
            return False

    _check_4p_gate(role, action, None, state, resolved)
    return True


def validate_payload(
    action: str,
    payload: dict[str, Any],
    *,
    ctx: ActionContext | None = None,
) -> None:
    """Validate `payload` for `action`."""
    if ctx is not None and action in FOUR_P_ONLY_ACTIONS and ctx.mode != "4P":
        raise UnknownAction(f"Unknown action: '{action}'.")

    if action == "set_power":
        if not isinstance(payload, dict) or "comms" not in payload:
            raise InvalidPayload("Payload must include integer 'comms'.")
        comms = payload["comms"]
        if (
            isinstance(comms, bool)
            or not isinstance(comms, int)
            or comms < environment.ALLOWED_COMMS_MIN
            or comms > environment.ALLOWED_COMMS_MAX
            or comms % environment.ALLOWED_COMMS_STEP != 0
        ):
            raise InvalidPayload("'comms' must be an integer in [20, 80] in steps of 5.")
        return

    if action == "toggle_vent":
        if not isinstance(payload, dict) or "vent" not in payload:
            raise InvalidPayload("Payload must include integer 'vent' in {1, 2, 3}.")
        vent = payload["vent"]
        if isinstance(vent, bool) or not isinstance(vent, int) or vent not in environment.VENT_IDS:
            raise InvalidPayload("'vent' must be 1, 2, or 3.")
        return

    if action == "override":
        if not isinstance(payload, dict):
            raise InvalidPayload("Payload must be a JSON object.")
        return

    puzzle = registry.get_for_action(action)
    puzzle.validate_payload(action, payload, ctx=ctx)


def apply(
    role: str,
    action: str,
    payload: dict[str, Any],
    state: dict[str, Any],
    *,
    ctx: ActionContext | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply `action` purely to a deep copy of `state`, returning (new_state, feedback)."""
    resolved = _resolve_ctx(state, ctx)
    if action in FOUR_P_ONLY_ACTIONS and resolved.mode != "4P":
        raise UnknownAction(f"Unknown action: '{action}'.")

    # 1. Coordinator actions (4P only, bypass lockout, no activity heat)
    if action in COORDINATOR_ACTIONS:
        if role != "coordinator":
            raise NotAllowed(f"Role '{role}' cannot perform action '{action}'.")
        if "environment" not in state:
            raise NotAllowed("Environment is not initialized for this session.")
        validate_payload(action, payload, ctx=resolved)
        config = environment.get_env_config(resolved.difficulty)
        if action == "set_power":
            return environment.set_power(state, payload["comms"], config, resolved.now_ms)
        if action == "toggle_vent":
            return environment.toggle_vent(state, payload["vent"], config, resolved.now_ms)
        return environment.override(state, config, resolved.now_ms)

    # 2. Player actions via puzzle registry
    puzzle = registry.get_for_action(action)
    allowed_roles = puzzle.actions.get(action, ())
    if role not in allowed_roles:
        raise NotAllowed(f"Role '{role}' cannot perform action '{action}'.")

    if action != "terminal_cmd":
        pstate = state.get("puzzles", {}).get(puzzle.key)
        if pstate is None:
            raise NotAllowed(f"Puzzle '{puzzle.key}' is not active in this session.")
        if pstate.get("status") == "solved":
            raise NotAllowed(f"Puzzle '{puzzle.key}' is already solved.")
        if action == "enter_auth" and pstate.get("auth", {}).get("status") == "ok":
            raise NotAllowed("Authorization code has already been accepted.")

    # Lockout check precedes payload validation so locked players always see system_locked
    if resolved.mode == "4P" and "environment" in state and role in ("hacker", "agent"):
        lockout_until = state["environment"].get("lockout_until_ms")
        if lockout_until is not None and resolved.now_ms < int(lockout_until):
            raise RuleError(
                "System locked due to thermal overheat.",
                code="system_locked",
                feedback={"lockout_remaining_ms": int(lockout_until) - resolved.now_ms},
            )

    puzzle.validate_payload(action, payload, ctx=resolved)
    _check_4p_gate(role, action, payload, state, resolved)

    new_state = copy.deepcopy(state)

    if action == "terminal_cmd":
        cmd = payload["cmd"]
        if cmd == "diag":
            new_state["revealed"]["hacker"]["serial"] = True
            serial = new_state["puzzles"]["wires"]["hidden"]["hacker"]["serial"]
            feedback: dict[str, Any] = {"cmd": "diag", "serial": serial}
        elif cmd == "scan":
            new_state["revealed"]["hacker"]["feed"] = True
            header = new_state["puzzles"]["otp"]["hidden"]["hacker"]["header"]
            feedback = {"cmd": "scan", "header": header}
        elif cmd == "clue":
            quiz_pstate = new_state["puzzles"].get("quiz")
            if quiz_pstate:
                qs = quiz_pstate.get("secrets", {}).get("questions", [])
                idx = int(quiz_pstate.get("current_round", 0))
                clue_text = qs[idx]["c"] if 0 <= idx < len(qs) else "All quiz rounds solved."
                feedback = {"cmd": "clue", "clue": clue_text}
            else:
                feedback = {"cmd": "clue", "clue": "Clue feed is only active in Education Mode."}
        else:
            cmds = ["diag", "scan", "help"]
            if "quiz" in new_state["puzzles"]:
                cmds.append("clue")
            feedback = {"cmd": "help", "commands": cmds}
    elif action == "enter_auth":
        expected_code = str(new_state.get("secrets", {}).get("auth_code", ""))
        submitted_code = payload["code"]
        if expected_code and secrets.compare_digest(submitted_code, expected_code):
            new_state["puzzles"]["otp"]["auth"] = {"status": "ok"}
            feedback = {"result": "accepted"}
        else:
            new_state["strikes"] += 1
            feedback = {"result": "rejected"}
    else:
        new_pstate, feedback = puzzle.apply(
            role,
            action,
            payload,
            new_state["puzzles"][puzzle.key],
            ctx=resolved,
        )
        new_state["puzzles"][puzzle.key] = new_pstate
        new_state["progress"]["solved"] = sum(
            1 for p in new_state["puzzles"].values() if p.get("status") == "solved"
        )
        new_state["progress"]["required"] = len(new_state["puzzles"])

        if puzzle.is_strike(feedback):
            new_state["strikes"] += 1

    # Accepted Hacker/Agent action in 4P adds instant activity heat
    if resolved.mode == "4P" and "environment" in new_state and role in ("hacker", "agent"):
        config = environment.get_env_config(resolved.difficulty)
        new_state, _ = environment.add_activity_heat(new_state, config, resolved.now_ms)

    return new_state, feedback


def check_outcome(state: dict[str, Any]) -> str | None:
    """Return 'WON', 'LOST', or None based on progress and strikes."""
    progress = state["progress"]
    if progress["solved"] >= progress["required"]:
        return "WON"
    if state["strikes"] >= state["max_strikes"]:
        return "LOST"
    return None
