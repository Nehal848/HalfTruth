"""Pure post-game analytics summary and timeline highlights over replay frames."""

from typing import Any

from django.conf import settings

from apps.game.broadcast import roles_for_mode
from apps.replay.classify import CLASS_INPUT
from apps.replay.engine import expand_frame_views

NEAR_MISS_REMAINING_MS = 10_000
CLUTCH_WIN_FRACTION = 0.10


def _longest_idle_gap(times: list[int], end_ms: int) -> int:
    """Estimate longest gap between [0, ...times, end_ms] for one role (heuristic)."""
    points = [0, *sorted(t for t in times if 0 <= t <= end_ms), end_ms]
    if len(points) < 2:
        return 0
    return max(points[i + 1] - points[i] for i in range(len(points) - 1))


def _explain_mistake(
    role: str,
    action_type: str,
    payload: dict[str, Any],
    answer_key: dict[str, Any],
) -> str:
    """Produce a judge-friendly post-game cause string without assuming keys exist."""
    key = answer_key or {}
    if action_type == "cut_wire":
        wire_id = payload.get("wire_id", "?")
        wires_key = key.get("wires") or {}
        sol_id = wires_key.get("solution_id")
        rule_idx = wires_key.get("fired_rule_index")
        if sol_id is not None and rule_idx is not None:
            return f"Agent cut wire #{wire_id}; rule #{rule_idx} pointed to wire #{sol_id}."
        if sol_id is not None:
            return f"Agent cut wire #{wire_id}; the correct wire was #{sol_id}."
        return f"Agent cut wrong wire #{wire_id}."

    if action_type == "enter_otp":
        code = payload.get("code", "?")
        expected = (key.get("otp") or {}).get("answer")
        if expected:
            return f"Agent entered OTP {code}; decoded answer was {expected}."
        return f"Agent entered wrong OTP {code}."

    if action_type == "enter_auth":
        code = payload.get("code", "?")
        expected = (key.get("coordinator") or {}).get("auth_code")
        if expected:
            return f"Agent entered Auth code {code}; Coordinator readout was {expected}."
        return f"Agent entered wrong Auth code {code}."

    if action_type == "env_overheat":
        reset_to = payload.get("reset_to", "?")
        return f"Reactor overheated to thermal limit (reset to {reset_to})."

    who = role or "system"
    return f"{who} triggered a strike via {action_type}."


def _compute_env_summary(
    expanded_views: list[dict[str, dict[str, Any]]],
    frames: list[dict[str, Any]],
    thresholds: dict[str, Any],
    duration_used_ms: int,
) -> dict[str, Any]:
    """Compute exact 4P environment statistics from projected coordinator frames."""
    peak_heat = 0.0
    overheats = 0
    total_lockout_ms = 0
    vault_above_auth_ms = 0
    vents_toggled = 0
    override_used = False
    override_at_ms: int | None = None
    override_applied_s = 0
    coord_actions = 0
    coord_by_action: dict[str, int] = {}

    arv = int(thresholds.get("auth_reveal_vault", 75)) if thresholds else 75

    active_lockout_until: int | None = None
    active_lockout_start: int | None = None

    prev_t = 0
    prev_vault = 50
    prev_heat = 0.0
    prev_rate = 0.0

    for idx, (frame, views) in enumerate(zip(frames, expanded_views, strict=True)):
        at_ms = int(frame.get("at_ms", 0))
        ev = frame.get("event", {})
        atype = ev.get("action_type", "")
        payload = ev.get("payload") or {}
        result = ev.get("result") or {}

        coord_view = views.get("coordinator") or {}
        env = coord_view.get("environment") or {}

        if idx > 0 and at_ms > prev_t:
            dt_s = (at_ms - prev_t) / 1000.0
            if prev_vault >= arv:
                vault_above_auth_ms += at_ms - prev_t
            interval_end_heat = max(0.0, min(100.0, prev_heat + prev_rate * dt_s))
            peak_heat = max(peak_heat, prev_heat, interval_end_heat)

        heat_block = env.get("heat") or {}
        if "value" in heat_block:
            cur_heat = float(heat_block["value"])
            cur_rate = float(heat_block.get("rate_per_s", 0.0))
            peak_heat = max(peak_heat, cur_heat)
            prev_heat = cur_heat
            prev_rate = cur_rate

        power_block = env.get("power") or {}
        if "vault" in power_block:
            prev_vault = int(power_block["vault"])

        prev_t = at_ms

        if ev.get("role") == "coordinator" and frame.get("class") == CLASS_INPUT:
            coord_actions += 1
            coord_by_action[atype] = coord_by_action.get(atype, 0) + 1

        if atype in ("vent_toggled", "toggle_vent"):
            vents_toggled += 1
        elif atype in ("override_used", "override"):
            override_used = True
            override_at_ms = at_ms
            override_applied_s = int(result.get("applied_s", payload.get("bonus_s", 0)) or 0)
        elif atype == "env_overheat":
            overheats += 1
            peak_heat = max(peak_heat, 100.0)
            lock_until = env.get("lockout_until_ms")
            if active_lockout_start is None:
                active_lockout_start = at_ms
            if lock_until is not None:
                active_lockout_until = int(lock_until)
        elif atype == "env_lockout_end":
            if active_lockout_start is not None:
                total_lockout_ms += max(0, at_ms - active_lockout_start)
                active_lockout_start = None
                active_lockout_until = None

    if duration_used_ms > prev_t:
        if prev_vault >= arv:
            vault_above_auth_ms += duration_used_ms - prev_t
        end_heat = max(
            0.0, min(100.0, prev_heat + prev_rate * ((duration_used_ms - prev_t) / 1000.0))
        )
        peak_heat = max(peak_heat, end_heat)

    if active_lockout_start is not None:
        end_bound = duration_used_ms
        if active_lockout_until is not None and frames:
            started_ref = 0
            last_coord_env = (expanded_views[-1].get("coordinator") or {}).get("environment") or {}
            last_heat_at = int((last_coord_env.get("heat") or {}).get("at_ms", 0))
            if last_heat_at >= 10**11 and last_heat_at >= frames[-1]["at_ms"]:
                started_ref = last_heat_at - frames[-1]["at_ms"]
            rel_lock_until = max(0, active_lockout_until - started_ref)
            end_bound = min(duration_used_ms, rel_lock_until)
        total_lockout_ms += max(0, end_bound - active_lockout_start)

    return {
        "peak_heat": round(peak_heat, 2),
        "overheats": overheats,
        "total_lockout_ms": total_lockout_ms,
        "vault_above_auth_ms": vault_above_auth_ms,
        "vents_toggled": vents_toggled,
        "override_used": {
            "used": override_used,
            "at_ms": override_at_ms,
            "applied_s": override_applied_s,
        },
        "coordinator_actions": coord_actions,
        "by_action": coord_by_action,
    }


def compute_summary(
    session_meta: dict[str, Any],
    frames: list[dict[str, Any]],
    answer_key: dict[str, Any],
    final_state: dict[str, Any] | None = None,
    deadline_segments: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    """Compute post-game outcome, role/module metrics, gaps, mistakes, and critical path."""
    mode = session_meta.get("mode", "3P")
    roles = roles_for_mode(mode)
    expanded = expand_frame_views(frames, roles)

    original_duration_ms = int(session_meta.get("original_duration_ms") or 600_000)
    final_deadline_ms = int(
        deadline_segments[-1]["to_ms"]
        if deadline_segments
        else (frames[-1]["deadline_ms"] if frames else original_duration_ms)
    )
    duration_used_ms = int(frames[-1]["at_ms"]) if frames else 0
    reason = str(session_meta.get("reason") or "")
    result = str(session_meta.get("status") or "")
    time_remaining_ms = 0 if reason == "timeout" else max(0, final_deadline_ms - duration_used_ms)

    strikes_used = int(
        ((final_state or {}).get("strikes") or 0)
        if final_state
        else (frames[-1]["strikes"] if frames else 0)
    )
    strikes_allowed = int(
        (final_state or {}).get("max_strikes") or (answer_key or {}).get("strikes_allowed") or 3
    )

    role_stats: dict[str, dict[str, Any]] = {
        r: {
            "action_count": 0,
            "accepted_count": 0,
            "wrong_count": 0,
            "by_action": {},
            "first_action_ms": None,
            "last_action_ms": None,
            "longest_idle_ms": 0,
            "_times": [],
        }
        for r in roles
    }

    wires_reveal_ms: int | None = None
    wires_solved_ms: int | None = None
    wires_attempts = 0
    wires_strikes = 0

    otp_reveal_ms: int | None = None
    otp_solved_ms: int | None = None
    otp_attempts = 0
    otp_strikes = 0
    auth_attempts = 0
    auth_strikes = 0

    input_events: list[tuple[int, str]] = []
    mistakes: list[dict[str, Any]] = []
    critical_path: list[dict[str, Any]] = []

    prev_auth_reveal = False
    prev_dual_ready = False
    thresholds = (answer_key.get("coordinator") or {}).get("thresholds") or {}
    htc = int(thresholds.get("hacker_terminal_comms", 50)) if thresholds else 50
    ov = int(thresholds.get("otp_vault", 50)) if thresholds else 50
    arv = int(thresholds.get("auth_reveal_vault", 75)) if thresholds else 75

    for i, frame in enumerate(frames):
        at_ms = int(frame.get("at_ms", 0))
        tag = frame.get("tag", "")
        ev_class = frame.get("class", "")
        ev = frame.get("event", {})
        role = ev.get("role", "")
        atype = ev.get("action_type", "")
        payload = ev.get("payload") or {}
        res = ev.get("result") or {}
        views = expanded[i] if i < len(expanded) else {}

        if ev_class == CLASS_INPUT and role in role_stats:
            rs = role_stats[role]
            rs["action_count"] += 1
            rs["by_action"][atype] = rs["by_action"].get(atype, 0) + 1
            rs["_times"].append(at_ms)
            if rs["first_action_ms"] is None:
                rs["first_action_ms"] = at_ms
            rs["last_action_ms"] = at_ms
            if tag == "strike":
                rs["wrong_count"] += 1
            else:
                rs["accepted_count"] += 1
            input_events.append((at_ms, role))

        if tag == "strike":
            mistakes.append(
                {
                    "i": frame["i"],
                    "seq": frame.get("seq"),
                    "at_ms": at_ms,
                    "role": role or "system",
                    "action_type": atype,
                    "summary": ev.get("summary", ""),
                    "explanation": _explain_mistake(role, atype, payload, answer_key),
                }
            )

        if atype == "terminal_cmd":
            cmd = payload.get("cmd")
            if cmd == "diag" and wires_reveal_ms is None:
                wires_reveal_ms = at_ms
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "reveal",
                        "label": "Hacker acquired hardware serial (diag)",
                    }
                )
            elif cmd == "scan" and otp_reveal_ms is None:
                otp_reveal_ms = at_ms
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "reveal",
                        "label": "Hacker intercepted OTP hex feed (scan)",
                    }
                )

        if atype == "cut_wire":
            wires_attempts += 1
            if res.get("result") == "wrong":
                wires_strikes += 1
            elif res.get("result") == "disarmed" and wires_solved_ms is None:
                wires_solved_ms = at_ms
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "solve",
                        "label": f"Agent disarmed Wires (#{payload.get('wire_id')})",
                    }
                )

        if atype == "enter_auth":
            auth_attempts += 1
            if res.get("result") == "rejected":
                auth_strikes += 1
            elif res.get("result") == "accepted":
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "auth",
                        "label": "Agent authorized 3-digit Auth Code",
                    }
                )

        if atype == "enter_otp":
            otp_attempts += 1
            if res.get("result") == "rejected":
                otp_strikes += 1
            elif res.get("result") == "accepted" and otp_solved_ms is None:
                otp_solved_ms = at_ms
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "solve",
                        "label": "Agent unlocked Vault with decoded OTP",
                    }
                )

        if atype in ("override_used", "override"):
            critical_path.append(
                {
                    "i": frame["i"],
                    "at_ms": at_ms,
                    "kind": "override",
                    "label": "Coordinator engaged Dead-Man Override",
                }
            )

        if mode == "4P":
            coord_env = (views.get("coordinator") or {}).get("environment") or {}
            power = coord_env.get("power") or {}
            comms_val = int(power.get("comms", 50))
            vault_val = int(power.get("vault", 50))
            if not prev_auth_reveal and vault_val >= arv:
                prev_auth_reveal = True
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "power",
                        "label": f"Coordinator revealed Auth Code (Vault {vault_val}%)",
                    }
                )
            if not prev_dual_ready and comms_val >= htc and vault_val >= ov:
                prev_dual_ready = True
                critical_path.append(
                    {
                        "i": frame["i"],
                        "at_ms": at_ms,
                        "kind": "power",
                        "label": f"Coordinator set dual-ready split ({comms_val}/{vault_val})",
                    }
                )

        if atype in ("game_ended", "game_expired"):
            end_res = res.get("result") or payload.get("result") or result
            end_rsn = res.get("reason") or payload.get("reason") or reason
            critical_path.append(
                {
                    "i": frame["i"],
                    "at_ms": at_ms,
                    "kind": "final",
                    "label": f"Mission {end_res} ({end_rsn})",
                }
            )

    for rs in role_stats.values():
        rs["longest_idle_ms"] = _longest_idle_gap(rs.pop("_times"), duration_used_ms)

    # Heuristic communication gaps >= REPLAY_IDLE_GAP_SECONDS
    gap_threshold_ms = int(getattr(settings, "REPLAY_IDLE_GAP_SECONDS", 15)) * 1000
    communication_gaps: list[dict[str, Any]] = []
    if input_events:
        first_t, first_role = input_events[0]
        if first_t >= gap_threshold_ms:
            communication_gaps.append(
                {
                    "start_ms": 0,
                    "end_ms": first_t,
                    "duration_ms": first_t,
                    "before_role": None,
                    "after_role": first_role,
                    "estimated": True,
                }
            )
        for idx in range(len(input_events) - 1):
            t1, r1 = input_events[idx]
            t2, r2 = input_events[idx + 1]
            diff = t2 - t1
            if diff >= gap_threshold_ms:
                communication_gaps.append(
                    {
                        "start_ms": t1,
                        "end_ms": t2,
                        "duration_ms": diff,
                        "before_role": r1,
                        "after_role": r2,
                        "estimated": True,
                    }
                )
        last_t, last_role = input_events[-1]
        tail_diff = duration_used_ms - last_t
        if tail_diff >= gap_threshold_ms:
            communication_gaps.append(
                {
                    "start_ms": last_t,
                    "end_ms": duration_used_ms,
                    "duration_ms": tail_diff,
                    "before_role": last_role,
                    "after_role": None,
                    "estimated": True,
                }
            )
    elif duration_used_ms >= gap_threshold_ms:
        communication_gaps.append(
            {
                "start_ms": 0,
                "end_ms": duration_used_ms,
                "duration_ms": duration_used_ms,
                "before_role": None,
                "after_role": None,
                "estimated": True,
            }
        )

    modules: dict[str, dict[str, Any]] = {
        "wires": {
            "solved": wires_solved_ms is not None,
            "solved_at_ms": wires_solved_ms,
            "time_to_solve_ms": wires_solved_ms,
            "first_reveal_ms": wires_reveal_ms,
            # Decision latency heuristic: time from first reveal (`diag`) to wire disarm
            "decision_latency_ms": (
                wires_solved_ms - wires_reveal_ms
                if wires_solved_ms is not None
                and wires_reveal_ms is not None
                and wires_solved_ms >= wires_reveal_ms
                else None
            ),
            "attempts": wires_attempts,
            "strikes_caused": wires_strikes,
        },
        "otp": {
            "solved": otp_solved_ms is not None,
            "solved_at_ms": otp_solved_ms,
            "time_to_solve_ms": otp_solved_ms,
            "first_reveal_ms": otp_reveal_ms,
            # Decision latency heuristic: time from first reveal (`scan`) to OTP disarm
            "decision_latency_ms": (
                otp_solved_ms - otp_reveal_ms
                if otp_solved_ms is not None
                and otp_reveal_ms is not None
                and otp_solved_ms >= otp_reveal_ms
                else None
            ),
            "attempts": otp_attempts,
            "strikes_caused": otp_strikes,
            **(
                {"auth_attempts": auth_attempts, "auth_strikes": auth_strikes}
                if mode == "4P"
                else {}
            ),
        },
    }

    env_summary = (
        _compute_env_summary(expanded, frames, thresholds, duration_used_ms)
        if mode == "4P"
        else None
    )

    return {
        "outcome": {
            "result": result,
            "reason": reason,
            "original_duration_ms": original_duration_ms,
            "final_deadline_ms": final_deadline_ms,
            "duration_used_ms": duration_used_ms,
            "time_remaining_ms": time_remaining_ms,
            "strikes_used": strikes_used,
            "strikes_allowed": strikes_allowed,
        },
        "roles": role_stats,
        "modules": modules,
        "communication_gaps": communication_gaps,
        "mistakes": mistakes,
        "environment": env_summary,
        "critical_path": critical_path,
    }


def compute_highlights(
    session_meta: dict[str, Any],
    frames: list[dict[str, Any]],
    summary: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build de-duplicated timeline highlight markers from replay frames & summary."""
    mode = session_meta.get("mode", "3P")
    roles = roles_for_mode(mode)
    expanded = expand_frame_views(frames, roles)

    near_miss_heat = float(getattr(settings, "REPLAY_NEAR_MISS_HEAT", 90))
    outcome_info = summary.get("outcome", {})
    max_strikes = int(outcome_info.get("strikes_allowed", 3))
    original_duration_ms = int(outcome_info.get("original_duration_ms") or 600_000)

    highlights: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()

    def _add(i: int, at_ms: int, kind: str, label: str) -> None:
        key = (i, kind)
        if key not in seen:
            seen.add(key)
            highlights.append({"i": i, "at_ms": at_ms, "kind": kind, "label": label})

    first_action_recorded = False
    strike_near_miss_recorded = False
    in_high_heat_episode = False

    for idx, frame in enumerate(frames):
        i = int(frame["i"])
        at_ms = int(frame["at_ms"])
        tag = frame.get("tag", "")
        ev_class = frame.get("class", "")
        ev = frame.get("event", {})
        atype = ev.get("action_type", "")
        role = ev.get("role", "") or "system"
        deadline_ms = int(frame.get("deadline_ms", original_duration_ms))
        strikes = int(frame.get("strikes", 0))
        views = expanded[idx] if idx < len(expanded) else {}

        if ev_class == CLASS_INPUT and not first_action_recorded:
            first_action_recorded = True
            _add(i, at_ms, "first_action", f"First action ({role}): {ev.get('summary', atype)}")

        if tag == "strike":
            _add(i, at_ms, "strike", f"Strike: {ev.get('summary', atype)}")

        if tag == "solve":
            _add(i, at_ms, "solve", f"Solved: {ev.get('summary', atype)}")
            if deadline_ms - at_ms < NEAR_MISS_REMAINING_MS:
                _add(
                    i,
                    at_ms,
                    "near_miss",
                    f"Near miss: solved with {(max(0, deadline_ms - at_ms) / 1000):.1f}s left",
                )

        if atype == "env_overheat":
            _add(
                i,
                at_ms,
                "overheat",
                f"Thermal overheat (strike #{ev.get('payload', {}).get('strikes', strikes)})",
            )

        if atype == "env_lockout_end":
            _add(i, at_ms, "lockout", "Thermal lockout cleared")

        if atype in ("override_used", "override"):
            _add(i, at_ms, "override", ev.get("summary", "Dead-Man Override"))

        # Near-miss on last life remaining (max_strikes - 1) before final strike
        if (
            max_strikes > 1
            and strikes == max_strikes - 1
            and not strike_near_miss_recorded
            and atype not in ("game_ended", "game_expired")
        ):
            strike_near_miss_recorded = True
            _add(
                i, at_ms, "near_miss", f"Near miss: {strikes}/{max_strikes} strikes (one life left)"
            )

        # Near-miss on heat >= REPLAY_NEAR_MISS_HEAT without overheating (once per excursion)
        if mode == "4P":
            if atype == "env_overheat":
                in_high_heat_episode = False
            else:
                coord_env = (views.get("coordinator") or {}).get("environment") or {}
                heat_val = float((coord_env.get("heat") or {}).get("value", 0.0))
                if near_miss_heat <= heat_val < 100.0:
                    if not in_high_heat_episode:
                        in_high_heat_episode = True
                        _add(
                            i,
                            at_ms,
                            "near_miss",
                            f"Near miss: heat reached {heat_val:.1f} without overheating",
                        )
                else:
                    in_high_heat_episode = False

        if atype in ("game_ended", "game_expired"):
            res = ev.get("result") or {}
            pl = ev.get("payload") or {}
            fin_result = res.get("result") or pl.get("result") or outcome_info.get("result")
            fin_reason = res.get("reason") or pl.get("reason") or outcome_info.get("reason")
            if (
                fin_result == "WON"
                and original_duration_ms > 0
                and (deadline_ms - at_ms) < (CLUTCH_WIN_FRACTION * original_duration_ms)
            ):
                _add(
                    i,
                    at_ms,
                    "clutch_win",
                    f"Clutch win with {max(0, deadline_ms - at_ms) / 1000:.1f}s remaining",
                )
            _add(i, at_ms, "final", f"Match {fin_result} ({fin_reason})")

    highlights.sort(key=lambda h: (h["at_ms"], h["i"], h["kind"]))
    return highlights
