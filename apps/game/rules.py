"""Game rules engine routing player and coordinator actions with 4P environment gating."""

import copy
import secrets
from typing import Any

from django.conf import settings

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
from apps.game.sequence import active_item, advance_sequence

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

COORDINATOR_ACTIONS = frozenset(
    {"set_power", "toggle_vent", "override", "review_token", "time_bank"}
)
FOUR_P_ONLY_ACTIONS = frozenset(
    {
        "set_power",
        "toggle_vent",
        "override",
        "enter_auth",
        "review_token",
        "time_bank",
        "rescue_support",
    }
)
SYNC_BONUS_ACTIONS = frozenset({"sync_bonus"})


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

    if action in SYNC_BONUS_ACTIONS:
        if role not in ("agent", "coordinator"):
            return False
        quiz_pstate = state.get("puzzles", {}).get("quiz")
        return bool(quiz_pstate and quiz_pstate.get("status") != "solved")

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

    if action in ("override", "review_token", "time_bank"):
        if not isinstance(payload, dict):
            raise InvalidPayload("Payload must be a JSON object.")
        return

    if action == "sync_bonus":
        if not isinstance(payload, dict) or payload.get("choice") not in ("time", "hint"):
            raise InvalidPayload("Payload must include choice: 'time' or 'hint'.")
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
        if action == "override":
            return environment.override(state, config, resolved.now_ms)
        if action == "time_bank":
            return _apply_time_bank(state, resolved)
        return _apply_review_token(state, resolved)

    if action in SYNC_BONUS_ACTIONS:
        if role not in ("agent", "coordinator"):
            raise NotAllowed(f"Role '{role}' cannot claim a Sync Bonus.")
        validate_payload(action, payload, ctx=resolved)
        return _apply_sync_bonus(state, payload, resolved)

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

    # Sequential Education schedule check
    if "sequence" in state and action != "terminal_cmd":
        cur_item = active_item(state)
        if action == "cut_wire" and cur_item != "wires":
            raise RuleError("That isn't open yet.", code="module_locked")
        if action in ("enter_otp", "enter_auth") and cur_item != "otp":
            raise RuleError("That isn't open yet.", code="module_locked")
        if action in ("answer_quiz", "round_submit") and not (
            cur_item and cur_item.startswith("quiz:")
        ):
            raise RuleError("There's no question right now.", code="quiz_not_active")
        if action == "round_interact" and not (cur_item and cur_item.startswith("quiz:")):
            raise RuleError("There's no active gate right now.", code="quiz_not_active")

    _check_4p_gate(role, action, payload, state, resolved)

    new_state = copy.deepcopy(state)

    if action == "terminal_cmd":
        cmd = payload["cmd"]
        if cmd == "diag":
            if "wires" not in new_state["puzzles"]:
                raise RuleError(
                    "diag is only available in Classic Bomb Defusal.", code="not_allowed"
                )
            new_state["revealed"]["hacker"]["serial"] = True
            serial = new_state["puzzles"]["wires"]["hidden"]["hacker"]["serial"]
            feedback: dict[str, Any] = {"cmd": "diag", "serial": serial}
        elif cmd == "scan":
            if "otp" not in new_state["puzzles"]:
                raise RuleError(
                    "scan is only available in Classic Bomb Defusal.", code="not_allowed"
                )
            new_state["revealed"]["hacker"]["feed"] = True
            header = new_state["puzzles"]["otp"]["hidden"]["hacker"]["header"]
            feedback = {"cmd": "scan", "header": header}
        elif cmd in ("hint", "clue"):
            quiz_pstate = new_state["puzzles"].get("quiz")
            cur_item = active_item(new_state) if "sequence" in new_state else "quiz:0"
            if not quiz_pstate or not (cur_item and cur_item.startswith("quiz:")):
                raise RuleError("Nothing to hint right now.", code="hint_not_needed")
            qs = quiz_pstate.get("secrets", {}).get("questions", [])
            idx = int(quiz_pstate.get("current_round", 0))
            if not (0 <= idx < len(qs)):
                raise RuleError("Nothing to hint right now.", code="hint_not_needed")

            card = qs[idx]
            ladder = list(card.get("hint_ladder") or [])
            if not ladder and card.get("c"):
                ladder = [str(card["c"])]
            max_lvl = max(1, len(ladder))
            cur_lvl = int(quiz_pstate.get("hint_level_round", 0))

            req_lvl_raw = payload.get("level")
            if req_lvl_raw is None:
                target_lvl = min(max_lvl, cur_lvl + 1)
            else:
                if (
                    isinstance(req_lvl_raw, bool)
                    or not isinstance(req_lvl_raw, int)
                    or not (1 <= req_lvl_raw <= 3)
                ):
                    raise InvalidPayload("'level' must be 1, 2, or 3.")
                target_lvl = min(max_lvl, req_lvl_raw)

            edu_meta = new_state.setdefault("education_meta", {})
            quiz_pstate["beat"] = "play"
            hint_cost_s = 0
            if target_lvl > cur_lvl:
                # Section 8.5 hint ladder costs: Level 1=1 use (1x), Level 2=1 use (1.5x), Level 3=2 uses (2x)
                use_cost = 2 if target_lvl >= 3 else 1
                hints_left = int(edu_meta.get("hints_left", 0))
                if hints_left < use_cost:
                    raise RuleError("Not enough hint charges left.", code="no_hints_left")
                edu_meta["hints_left"] = hints_left - use_cost
                quiz_pstate["hint_used_round"] = True
                quiz_pstate["hint_level_round"] = target_lvl
                unlocked = list(ladder[:target_lvl])
                quiz_pstate["unlocked_hints_round"] = unlocked
                if target_lvl >= 2:
                    eliminated = list(quiz_pstate.get("eliminated_options", []))
                    for ni in card.get("narrow_indices", []):
                        if ni not in eliminated:
                            eliminated.append(ni)
                    quiz_pstate["eliminated_options"] = eliminated
                if target_lvl >= 3:
                    quiz_pstate["strong_hints_used"] = (
                        int(quiz_pstate.get("strong_hints_used", 0)) + 1
                    )

                base_cost = int(
                    edu_meta.get(
                        "hint_cost_s", settings.HT_HINT_COST_S.get(resolved.difficulty, 10)
                    )
                )
                if bool(quiz_pstate.get("relaxed", False)) or bool(edu_meta.get("relaxed", False)):
                    hint_cost_s = 0
                elif target_lvl == 2:
                    hint_cost_s = int(round(base_cost * 1.5))
                elif target_lvl >= 3:
                    hint_cost_s = base_cost * 2
                else:
                    hint_cost_s = base_cost
            else:
                unlocked = list(quiz_pstate.get("unlocked_hints_round") or ladder[:cur_lvl])

            feedback = {
                "cmd": cmd,
                "level": int(quiz_pstate.get("hint_level_round", target_lvl)),
                "clue": unlocked[-1] if unlocked else str(card.get("c", "")),
                "unlocked_hints": unlocked,
                "hints_left": int(edu_meta.get("hints_left", 0)),
                "hint_cost_s": hint_cost_s,
            }
        else:
            if "quiz" in new_state["puzzles"] and "wires" in new_state["puzzles"]:
                cmds = ["hint", "diag", "scan", "help"]
            elif "quiz" in new_state["puzzles"]:
                cmds = ["hint", "help"]
            else:
                cmds = ["diag", "scan", "help"]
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

        if puzzle.key == "rescue":
            if action == "rescue_support" and "environment" in new_state:
                kind = str(payload.get("kind", "stabilize")).strip().lower()
                if kind == "restart":
                    new_state["environment"]["lockout_until_ms"] = None
                    new_state["environment"]["heat"]["value"] = max(
                        0.0, float(new_state["environment"]["heat"]["value"]) - 20.0
                    )
                elif kind == "isolate":
                    new_state["environment"]["heat"]["value"] = max(
                        0.0, float(new_state["environment"]["heat"]["value"]) - 25.0
                    )
            if "rescue_meta" in new_state:
                new_state["rescue_meta"]["hints_left"] = int(new_pstate.get("hints_left", 0))
                new_state["rescue_meta"]["support_left"] = (
                    int(new_pstate.get("support_left", 0)) if resolved.mode == "4P" else 0
                )
            new_state["progress"]["solved"] = int(new_pstate.get("solved_count", 0))
            new_state["progress"]["required"] = len(
                new_pstate.get("secrets", {}).get("challenges", [])
            )
        elif "sequence" in new_state:
            item_done = (
                (action == "cut_wire" and new_pstate.get("status") == "solved")
                or (action == "enter_otp" and new_pstate.get("status") == "solved")
                or (
                    action in ("answer_quiz", "round_submit")
                    and feedback.get("result") == "correct"
                )
            )
            if item_done:
                advance_sequence(
                    new_state,
                    resolved_status="solved",
                    now_ms=resolved.now_ms,
                    difficulty=resolved.difficulty,
                )
            items = new_state["sequence"].get("items", {})
            new_state["progress"]["solved"] = sum(
                1 for st_val in items.values() if st_val in ("solved", "missed")
            )
            new_state["progress"]["required"] = len(new_state["sequence"].get("schedule", []))
        else:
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
        if action in ("terminal_cmd", "rescue_hint") and feedback.get("hint_cost_s", 0) > 0:
            extra_hint_heat = max(0.0, float(settings.HT_HEAT_HINT) - float(config["action_heat"]))
            if extra_hint_heat > 0:
                heat_val = float(new_state["environment"]["heat"]["value"])
                new_state["environment"]["heat"]["value"] = min(100.0, heat_val + extra_hint_heat)

    return new_state, feedback


def _apply_review_token(
    state: dict[str, Any], resolved: ActionContext
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Eliminate one decoy/wrong option from the active Education Gate (4P Coordinator)."""
    new_state = copy.deepcopy(state)
    cur_item = active_item(new_state)
    quiz_pstate = new_state.get("puzzles", {}).get("quiz")
    if not quiz_pstate or not (cur_item and cur_item.startswith("quiz:")):
        raise RuleError("A review token can't be used on this gate.", code="review_unavailable")
    if quiz_pstate.get("review_used_round"):
        raise RuleError(
            "A review token has already been used on this gate.", code="review_unavailable"
        )

    edu_meta = new_state.setdefault("education_meta", {})
    tokens_left = int(edu_meta.get("review_tokens_left", 0))
    if tokens_left <= 0:
        raise RuleError("No review tokens left.", code="review_limit")

    questions = quiz_pstate.get("secrets", {}).get("questions", [])
    idx = int(quiz_pstate.get("current_round", 0))
    if not (0 <= idx < len(questions)):
        raise RuleError("A review token can't be used on this gate.", code="review_unavailable")
    q_obj = questions[idx]
    fmt = str(q_obj.get("format") or "split_question")

    eliminated = list(quiz_pstate.get("eliminated_options", []))
    target_idx: int | None = None
    if fmt in ("split_question", "half_truth"):
        options = list(q_obj.get("o") or q_obj.get("agent", {}).get("options", []))
        remaining_indices = [i for i in range(len(options)) if i not in eliminated]
        if q_obj.get("type") == "truefalse" or len(remaining_indices) <= 2:
            raise RuleError("A review token can't be used on this gate.", code="review_unavailable")
        correct_idx = int(q_obj.get("a", q_obj.get("answer", 0)))
        target_idx = next((i for i in remaining_indices if i != correct_idx), None)
    elif fmt == "odd_one_out":
        correct_set = {int(x) for x in q_obj.get("answer", [])}
        remaining_indices = [i for i in range(6) if i not in eliminated]
        if len(remaining_indices) <= 3:
            raise RuleError("Not enough decoys remain.", code="review_unavailable")
        target_idx = next((i for i in remaining_indices if i not in correct_set), None)
    else:
        raise RuleError("Review tokens apply to option/decoy gates.", code="review_unavailable")

    if target_idx is None:
        raise RuleError("A review token can't be used on this gate.", code="review_unavailable")

    eliminated.append(target_idx)
    quiz_pstate["eliminated_options"] = eliminated
    quiz_pstate["review_used_round"] = True
    edu_meta["review_tokens_left"] = tokens_left - 1

    if "environment" in new_state:
        heat_val = float(new_state["environment"]["heat"]["value"])
        new_state["environment"]["heat"]["value"] = min(
            100.0, heat_val + float(settings.HT_HEAT_REVIEW)
        )

    return new_state, {
        "result": "review_used",
        "eliminated_index": target_idx,
        "review_tokens_left": edu_meta["review_tokens_left"],
    }


def _apply_time_bank(
    state: dict[str, Any], resolved: ActionContext
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Spend one Coordinator Time Bank charge in 4P Education to add +10s."""
    new_state = copy.deepcopy(state)
    quiz_pstate = new_state.get("puzzles", {}).get("quiz")
    if not quiz_pstate or quiz_pstate.get("status") == "solved":
        raise RuleError(
            "Time Bank is only available during an active Education expedition.",
            code="bonus_unavailable",
        )
    edu_meta = new_state.setdefault("education_meta", {})
    left = int(edu_meta.get("time_bank_left", 0))
    if left <= 0:
        raise RuleError("No Time Bank charges remaining.", code="bonus_unavailable")
    edu_meta["time_bank_left"] = left - 1
    seq = new_state.get("sequence")
    if isinstance(seq, dict) and seq.get("round_expires_at_ms") is not None:
        seq["round_expires_at_ms"] = int(seq["round_expires_at_ms"]) + 10000
    return new_state, {
        "result": "time_bank_used",
        "bonus_s": 10,
        "time_bank_left": edu_meta["time_bank_left"],
    }


def _apply_sync_bonus(
    state: dict[str, Any],
    payload: dict[str, Any],
    resolved: ActionContext,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Claim the 3-streak Sync Meter bonus (+10s clock or +1 free hint)."""
    new_state = copy.deepcopy(state)
    quiz_pstate = new_state.get("puzzles", {}).get("quiz")
    if not quiz_pstate or not quiz_pstate.get("sync_bonus_available"):
        raise RuleError("Sync Meter is not yet full (need 3 streak).", code="bonus_unavailable")
    choice = str(payload["choice"])
    quiz_pstate["sync_bonus_available"] = False
    quiz_pstate["sync_streak"] = 0
    edu_meta = new_state.setdefault("education_meta", {})

    if choice == "hint":
        edu_meta["hints_left"] = int(edu_meta.get("hints_left", 0)) + 1
        return new_state, {
            "result": "sync_bonus_hint",
            "hints_left": edu_meta["hints_left"],
        }

    seq = new_state.get("sequence")
    if isinstance(seq, dict) and seq.get("round_expires_at_ms") is not None:
        seq["round_expires_at_ms"] = int(seq["round_expires_at_ms"]) + 10000
    return new_state, {
        "result": "sync_bonus_time",
        "bonus_s": 10,
    }


def check_outcome(state: dict[str, Any]) -> str | None:
    """Return 'WON', 'LOST', or None based on progress, pass mark, and strikes."""
    if state["strikes"] >= state["max_strikes"]:
        return "LOST"
    progress = state["progress"]
    if progress["solved"] >= progress["required"]:
        quiz = state.get("puzzles", {}).get("quiz")
        if isinstance(quiz, dict):
            rounds = max(1, int(quiz.get("rounds", 1)))
            correct = int(quiz.get("correct_count", 0))
            pass_mark = float(
                state.get("education_meta", {}).get("pass_mark", settings.HT_PASS_MARK)
            )
            if (correct / rounds) + 1e-9 < pass_mark:
                return "LOST"
        return "WON"
    return None
