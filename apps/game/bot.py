"""Projection-only team bots (3P & 4P virtual clock) and single-role guessers."""

import copy
import random
import string
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from django.conf import settings

from apps.game import environment, projector, rules
from apps.game.puzzles.base import ActionContext
from apps.game.puzzles.otp import apply_modifier, parse_feed, shift_decode
from apps.game.puzzles.wires import (
    SERIAL_PROPERTIES,
    TARGET_TEXT,
    WIRE_FACTS,
    evaluate_rulebook,
)

_SERIAL_PHRASE_TO_KEY = {phrase: key for key, (_, phrase) in SERIAL_PROPERTIES.items()}
_WIRE_PHRASE_TO_KEY = {phrase: key for key, (_, phrase) in WIRE_FACTS.items()}
_TARGET_PHRASE_TO_KEY = {phrase: key for key, phrase in TARGET_TEXT.items()}

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def parse_rulebook_lines(lines: list[str]) -> list[dict[str, Any]]:
    """Parse human-readable Analyst rulebook strings back into evaluable rules."""
    parsed: list[dict[str, Any]] = []
    for line in lines:
        if line.startswith("Otherwise, cut "):
            target_phrase = line.removeprefix("Otherwise, cut ").removesuffix(".")
            parsed.append({"if": {}, "then": _TARGET_PHRASE_TO_KEY[target_phrase]})
            continue

        body = line.removeprefix("If ")
        cond_part, target_phrase = body.rsplit(", cut ", 1)
        target_phrase = target_phrase.removesuffix(".")
        cond: dict[str, str] = {}
        for clause in cond_part.split(" and "):
            if clause in _SERIAL_PHRASE_TO_KEY:
                cond["serial"] = _SERIAL_PHRASE_TO_KEY[clause]
            elif clause in _WIRE_PHRASE_TO_KEY:
                cond["wire"] = _WIRE_PHRASE_TO_KEY[clause]
            else:
                raise ValueError(f"Unrecognized rule clause: '{clause}'")
        parsed.append({"if": cond, "then": _TARGET_PHRASE_TO_KEY[target_phrase]})
    return parsed


def next_bot_actions(projections: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute next required Hacker/Analyst/Agent actions strictly from 3P/unlocked projections."""
    hacker = projections["hacker"]["private"]
    analyst = projections["analyst"]["private"]
    agent = projections["agent"]["private"]
    puzzles_meta = projections["agent"]["puzzles"]

    actions: list[dict[str, Any]] = []
    revealed = hacker.get("revealed", {})
    if not revealed.get("serial"):
        actions.append({"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "diag"}})
    if not revealed.get("feed"):
        actions.append({"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "scan"}})
    if actions:
        return actions

    if puzzles_meta.get("wires", {}).get("status") != "solved":
        parsed_rules = parse_rulebook_lines(analyst["rulebook"])
        wire_id = evaluate_rulebook(parsed_rules, hacker["serial"], agent["wires"])
        actions.append({"role": "agent", "action": "cut_wire", "payload": {"wire_id": wire_id}})

    if puzzles_meta.get("otp", {}).get("status") != "solved":
        cipher = parse_feed(hacker["feed"])
        pattern = analyst["header_table"][hacker["header"]]
        modifier = analyst["led_table"][agent["led"]]
        answer = apply_modifier(shift_decode(cipher, pattern), modifier)
        actions.append({"role": "agent", "action": "enter_otp", "payload": {"code": answer}})

    return actions


def _can_solve_otp(projections: dict[str, dict[str, Any]]) -> bool:
    hacker = projections["hacker"]["private"]
    return bool(hacker.get("revealed", {}).get("feed") and "feed" in hacker and "header" in hacker)


def _decode_otp(projections: dict[str, dict[str, Any]]) -> str:
    hacker = projections["hacker"]["private"]
    analyst = projections["analyst"]["private"]
    agent = projections["agent"]["private"]
    cipher = parse_feed(hacker["feed"])
    pattern = analyst["header_table"][hacker["header"]]
    modifier = analyst["led_table"][agent["led"]]
    return apply_modifier(shift_decode(cipher, pattern), modifier)


def _competent_next_step(
    projections: dict[str, dict[str, Any]],
    memory: dict[str, Any],
    now_ms: int,
    remaining_ms: int,
    difficulty: str,
) -> dict[str, Any] | None:
    """Pick the next single 4P action strictly from role projections + remembered auth code."""
    coord_proj = projections["coordinator"]
    env = coord_proj["environment"]
    thresholds = projections["analyst"]["ops_manual"]["thresholds"]
    htc = int(thresholds["hacker_terminal_comms"])
    ov = int(thresholds["otp_vault"])
    arv = int(thresholds["auth_reveal_vault"])

    if env.get("auth_code"):
        memory["auth_code"] = env["auth_code"]

    heat = float(env["heat"]["value"])
    rate = float(env["heat"]["rate_per_s"])
    comms = int(env["power"]["comms"])
    vault = int(env["power"]["vault"])
    vents = env["vents"]
    max_open = int(env["max_open_vents"])
    locked = env.get("lockout_until_ms") is not None and now_ms < int(env["lockout_until_ms"])

    open_count = sum(1 for v in vents if v["open"])
    closed_ready = [
        v
        for v in vents
        if not v["open"] and (v["cooldown_until_ms"] is None or now_ms >= v["cooldown_until_ms"])
    ]
    open_ready = [
        v
        for v in vents
        if v["open"] and (v["cooldown_until_ms"] is None or now_ms >= v["cooldown_until_ms"])
    ]

    env_cfg = environment.get_env_config(difficulty)
    max_safe_override = float(env_cfg["override_max_heat_to_use"])

    # 1. Override only if time is short (< 90s) and heat is safely below limit
    if env["override"]["available"] and remaining_ms <= 90_000 and heat < max_safe_override - 2.0:
        return {"role": "coordinator", "action": "override", "payload": {}}

    # 2. Thermal management first: open vents proactively if heating or heat >= 28
    if (heat >= 28.0 or rate > 0.2) and open_count < max_open and closed_ready:
        return {
            "role": "coordinator",
            "action": "toggle_vent",
            "payload": {"vent": closed_ready[0]["id"]},
        }

    if heat <= 5.0 and rate < -0.1 and open_ready:
        return {
            "role": "coordinator",
            "action": "toggle_vent",
            "payload": {"vent": open_ready[0]["id"]},
        }

    # 3. Coordinator reads Auth Code by boosting vault to >= auth_reveal_vault
    auth_ok = projections["agent"]["systems"]["auth_ok"]
    if not auth_ok and not memory.get("auth_code"):
        if vault < arv:
            return {
                "role": "coordinator",
                "action": "set_power",
                "payload": {"comms": 100 - arv},
            }
        return None

    # 4. Restoring comms / satisfying both Hacker & Agent (htc + ov <= 100)
    hacker_priv = projections["hacker"]["private"]
    revealed = hacker_priv.get("revealed", {})
    need_terminal = not revealed.get("serial") or not revealed.get("feed")
    target_comms = htc if need_terminal else min(htc, 100 - ov)
    if (need_terminal and comms < htc) or (100 - comms < ov):
        if comms != target_comms:
            return {
                "role": "coordinator",
                "action": "set_power",
                "payload": {"comms": target_comms},
            }

    if locked:
        return None

    # 5. Hacker & Agent progress
    if not revealed.get("serial") and projections["hacker"]["systems"]["comms_online"]:
        return {"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "diag"}}
    if not revealed.get("feed") and projections["hacker"]["systems"]["comms_online"]:
        return {"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "scan"}}

    agent_puzzles = projections["agent"]["puzzles"]
    if agent_puzzles.get("wires", {}).get("status") != "solved" and revealed.get("serial"):
        parsed_rules = parse_rulebook_lines(projections["analyst"]["private"]["rulebook"])
        wire_id = evaluate_rulebook(
            parsed_rules,
            hacker_priv["serial"],
            projections["agent"]["private"]["wires"],
        )
        return {"role": "agent", "action": "cut_wire", "payload": {"wire_id": wire_id}}

    if not auth_ok and memory.get("auth_code") and projections["agent"]["systems"]["vault_online"]:
        return {
            "role": "agent",
            "action": "enter_auth",
            "payload": {"code": memory["auth_code"]},
        }

    if (
        agent_puzzles.get("otp", {}).get("status") != "solved"
        and auth_ok
        and _can_solve_otp(projections)
        and projections["agent"]["systems"]["vault_online"]
    ):
        return {
            "role": "agent",
            "action": "enter_otp",
            "payload": {"code": _decode_otp(projections)},
        }

    return None


def _sloppy_coordinator_step(
    projections: dict[str, dict[str, Any]],
    rng: random.Random,
    now_ms: int,
    step_count: int,
) -> dict[str, Any] | None:
    """Sloppy Coordinator: uncoordinated power swings and clumsy vent toggling."""
    coord_env = projections["coordinator"]["environment"]
    vents = coord_env["vents"]
    max_open = int(coord_env["max_open_vents"])
    open_count = sum(1 for v in vents if v["open"])

    # Periodically make sub-optimal / random coordinator decisions
    choice = rng.random()
    if choice < 0.55:
        target_comms = rng.choice(tuple(range(20, 85, 5)))
        if target_comms != coord_env["power"]["comms"]:
            return {
                "role": "coordinator",
                "action": "set_power",
                "payload": {"comms": target_comms},
            }
    elif choice < 0.90:
        ready = [
            v for v in vents if v["cooldown_until_ms"] is None or now_ms >= v["cooldown_until_ms"]
        ]
        # Avoid impossible vent_limit error in sloppy planner; just toggle unpredictably
        valid = [v for v in ready if v["open"] or open_count < max_open]
        if valid:
            pick = rng.choice(valid)
            return {
                "role": "coordinator",
                "action": "toggle_vent",
                "payload": {"vent": pick["id"]},
            }

    # Occasionally attempt progress only when random power split happens to line up
    if step_count % 2 == 1 and not (
        coord_env.get("lockout_until_ms") is not None and now_ms < coord_env["lockout_until_ms"]
    ):
        if projections["hacker"]["systems"]["comms_online"]:
            rev = projections["hacker"]["private"].get("revealed", {})
            if not rev.get("serial"):
                return {"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "diag"}}
            if not rev.get("feed"):
                return {"role": "hacker", "action": "terminal_cmd", "payload": {"cmd": "scan"}}
    return None


def simulate_4p_with_bot(
    initial_state: dict[str, Any],
    *,
    coordinator_strategy: str = "competent",
    seed: int | None = None,
    step_ms: int | None = None,
    duration_ms: int | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Run a full 4P virtual-clock simulation through rules.prepare + rules.apply.

    `coordinator_strategy`: "competent" | "idle" | "sloppy".
    Returns `(final_state, timeline, summary)`.
    """
    state = copy.deepcopy(initial_state)
    difficulty = state.get("meta", {}).get("difficulty", "normal")
    mode = state.get("meta", {}).get("mode", "4P")
    base_seed = state.get("meta", {}).get("final_seed", state.get("meta", {}).get("seed", 0))
    rng = random.Random(  # noqa: S311
        f"sim4p:{base_seed}:{seed if seed is not None else coordinator_strategy}"
    )

    total_duration_ms = (
        int(settings.GAME_DURATION_SECONDS[mode][difficulty]) * 1000
        if duration_ms is None
        else int(duration_ms)
    )
    deadline_ms = total_duration_ms
    started_ms = int(state["environment"]["heat"]["at_ms"])
    now_ms = started_ms

    default_step = 4_000 if coordinator_strategy == "competent" else 12_000
    base_interval = default_step if step_ms is None else int(step_ms)

    timeline: list[dict[str, Any]] = []
    memory: dict[str, Any] = {}
    overheats = 0
    action_count = 0

    for step_idx in range(300):
        # Advance clock with deterministic human-like spacing
        if step_idx > 0:
            jitter = rng.randint(-min(1000, base_interval // 4), base_interval // 2)
            now_ms += max(500, base_interval + jitter)
        else:
            now_ms += max(500, base_interval // 2)

        if now_ms >= started_ms + deadline_ms:
            now_ms = started_ms + deadline_ms

        ctx = ActionContext(now_ms=now_ms, started_ms=started_ms, mode=mode, difficulty=difficulty)
        state, env_events = rules.prepare(state, ctx)
        for ev in env_events:
            if ev["type"] == "env_overheat":
                overheats += 1
            timeline.append({"t_ms": ev["at_ms"] - started_ms, "role": "system", **ev})

        outcome = rules.check_outcome(state)
        if outcome is not None:
            break
        if now_ms >= started_ms + deadline_ms:
            break

        now_dt = _EPOCH + timedelta(milliseconds=now_ms)
        started_dt = _EPOCH + timedelta(milliseconds=started_ms)
        projections = {
            role: projector.project(
                state,
                role,
                started_at=started_dt,
                now=now_dt,
                duration_ms=total_duration_ms,
            )
            for role in ("hacker", "analyst", "agent", "coordinator")
        }

        if coordinator_strategy == "competent":
            rem_ms = max(0, (started_ms + deadline_ms) - now_ms)
            action_spec = _competent_next_step(projections, memory, now_ms, rem_ms, difficulty)
        elif coordinator_strategy == "idle":
            # Hacker/Agent try only if default 50/50 permits & not locked (auth_code never revealed)
            action_spec = None
            env = projections["coordinator"]["environment"]
            if not (env.get("lockout_until_ms") and now_ms < env["lockout_until_ms"]):
                rev = projections["hacker"]["private"].get("revealed", {})
                if not rev.get("serial") and projections["hacker"]["systems"]["comms_online"]:
                    action_spec = {
                        "role": "hacker",
                        "action": "terminal_cmd",
                        "payload": {"cmd": "diag"},
                    }
                elif not rev.get("feed") and projections["hacker"]["systems"]["comms_online"]:
                    action_spec = {
                        "role": "hacker",
                        "action": "terminal_cmd",
                        "payload": {"cmd": "scan"},
                    }
                elif projections["agent"]["puzzles"].get("wires", {}).get(
                    "status"
                ) != "solved" and rev.get("serial"):
                    parsed_rules = parse_rulebook_lines(
                        projections["analyst"]["private"]["rulebook"]
                    )
                    wire_id = evaluate_rulebook(
                        parsed_rules,
                        projections["hacker"]["private"]["serial"],
                        projections["agent"]["private"]["wires"],
                    )
                    action_spec = {
                        "role": "agent",
                        "action": "cut_wire",
                        "payload": {"wire_id": wire_id},
                    }
        elif coordinator_strategy == "sloppy":
            # Even if sloppy coordinator triggers reveal, they stumble unpredictably
            coord_env = projections["coordinator"]["environment"]
            if coord_env.get("auth_code"):
                memory["auth_code"] = coord_env["auth_code"]
            locked = bool(
                coord_env.get("lockout_until_ms") is not None
                and now_ms < int(coord_env["lockout_until_ms"])
            )
            if not locked and rng.random() < 0.40:
                if (
                    memory.get("auth_code")
                    and not projections["agent"]["systems"]["auth_ok"]
                    and projections["agent"]["systems"]["vault_online"]
                ):
                    action_spec = {
                        "role": "agent",
                        "action": "enter_auth",
                        "payload": {"code": memory["auth_code"]},
                    }
                elif (
                    projections["agent"]["puzzles"].get("otp", {}).get("status") != "solved"
                    and projections["agent"]["systems"]["auth_ok"]
                    and _can_solve_otp(projections)
                    and projections["agent"]["systems"]["vault_online"]
                ):
                    action_spec = {
                        "role": "agent",
                        "action": "enter_otp",
                        "payload": {"code": _decode_otp(projections)},
                    }
                elif projections["agent"]["puzzles"].get("wires", {}).get(
                    "status"
                ) != "solved" and projections["hacker"]["private"].get("revealed", {}).get(
                    "serial"
                ):
                    parsed_rules = parse_rulebook_lines(
                        projections["analyst"]["private"]["rulebook"]
                    )
                    wire_id = evaluate_rulebook(
                        parsed_rules,
                        projections["hacker"]["private"]["serial"],
                        projections["agent"]["private"]["wires"],
                    )
                    action_spec = {
                        "role": "agent",
                        "action": "cut_wire",
                        "payload": {"wire_id": wire_id},
                    }
                else:
                    action_spec = _sloppy_coordinator_step(projections, rng, now_ms, step_idx)
            else:
                action_spec = _sloppy_coordinator_step(projections, rng, now_ms, step_idx)
        else:
            raise ValueError(f"Unknown coordinator_strategy '{coordinator_strategy}'.")

        if action_spec is None:
            continue

        state, fb = rules.apply(
            action_spec["role"],
            action_spec["action"],
            action_spec["payload"],
            state,
            ctx=ctx,
        )
        action_count += 1
        if action_spec["action"] == "override":
            deadline_ms += int(fb["bonus_s"]) * 1000

        state, post_events = rules.prepare(state, ctx)
        for ev in post_events:
            if ev["type"] == "env_overheat":
                overheats += 1
            timeline.append({"t_ms": ev["at_ms"] - started_ms, "role": "system", **ev})

        timeline.append(
            {
                "t_ms": now_ms - started_ms,
                "role": action_spec["role"],
                "type": action_spec["action"],
                "payload": action_spec["payload"],
                "feedback": fb,
                "heat": round(state["environment"]["heat"]["value"], 2),
                "comms": state["environment"]["power"]["comms"],
                "vault": state["environment"]["power"]["vault"],
            }
        )

        outcome = rules.check_outcome(state)
        if outcome is not None:
            break

    final_outcome = rules.check_outcome(state) or "LOST"
    elapsed_ms = min(now_ms - started_ms, deadline_ms)
    summary = {
        "outcome": final_outcome,
        "overheats": overheats,
        "strikes": state["strikes"],
        "elapsed_ms": elapsed_ms,
        "duration_ms": total_duration_ms,
        "elapsed_ratio": round(elapsed_ms / total_duration_ms, 4) if total_duration_ms else 1.0,
        "actions": action_count,
        "reason": (
            "completed"
            if final_outcome == "WON"
            else ("strikes" if state["strikes"] >= state["max_strikes"] else "timeout")
        ),
    }
    return state, timeline, summary


def play_state_with_bot(
    initial_state: dict[str, Any],
    *,
    apply_fn: (
        Callable[[str, str, dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]
        | None
    ) = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run the projection-only team bot to completion on 3P or 4P `initial_state`."""
    if (
        apply_fn is None
        and initial_state.get("meta", {}).get("mode") == "4P"
        and "environment" in initial_state
    ):
        final_state, timeline, _ = simulate_4p_with_bot(
            initial_state, coordinator_strategy="competent"
        )
        return final_state, timeline

    stepper = rules.apply if apply_fn is None else apply_fn
    state = initial_state
    history: list[dict[str, Any]] = []

    for _ in range(10):
        if rules.check_outcome(state) is not None:
            break
        projections = {
            role: projector.project(state, role) for role in ("hacker", "analyst", "agent")
        }
        batch = next_bot_actions(projections)
        if not batch:
            break
        for step in batch:
            state, feedback = stepper(
                step["role"],
                step["action"],
                step["payload"],
                state,
            )
            history.append({**step, "feedback": feedback})
            if rules.check_outcome(state) is not None:
                break

    return state, history


def single_role_guess(
    role: str,
    projection: dict[str, Any],
    rng: random.Random,
    *,
    default_wire_count: int = 5,
    default_otp_length: int = 6,
) -> dict[str, Any]:
    """Guess wire_id and OTP code using only a single role's projection."""
    priv = projection.get("private", {})
    if role == "agent" and "wires" in priv:
        wire_ids = [w["id"] for w in priv["wires"]]
        wire_id = rng.choice(wire_ids)
    else:
        wire_count = projection.get("puzzles", {}).get("wires", {}).get("wire_count")
        wire_id = rng.randint(1, wire_count or default_wire_count)

    otp_len = (
        priv.get("otp_length")
        or projection.get("puzzles", {}).get("otp", {}).get("otp_length")
        or default_otp_length
    )
    otp_guess = "".join(rng.choice(string.digits) for _ in range(otp_len))
    return {"wire_id": wire_id, "otp": otp_guess}
