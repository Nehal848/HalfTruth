"""Pure unit tests for replay engine, tamper detection, verification, summary, and highlights."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from apps.game import environment, projector, rules
from apps.game.broadcast import build_answer_key, roles_for_mode
from apps.game.canonical import canonical_json, sha256_hex
from apps.game.generator import generate_valid_state
from apps.game.puzzles.base import ActionContext
from apps.replay import engine as replay_engine
from apps.replay.classify import event_summary
from apps.replay.engine import (
    GENESIS_HASH,
    expand_frame_views,
    frame_state,
    replay,
    verify_replay,
)
from apps.replay.services import verify_export_payload
from apps.replay.summary import compute_highlights, compute_summary

ROOT = Path(__file__).resolve().parent.parent


def _append_sim_row(
    rows: list[dict[str, Any]],
    *,
    role: str,
    action_type: str,
    payload: dict[str, Any],
    result: dict[str, Any],
    at_ms: int,
) -> dict[str, Any]:
    seq = len(rows) + 1
    prev_hash = rows[-1]["hash"] if rows else GENESIS_HASH
    body = canonical_json(
        {
            "seq": seq,
            "role": role,
            "action_type": action_type,
            "payload": payload,
            "result": result,
            "at_ms": at_ms,
        }
    )
    row = {
        "seq": seq,
        "role": role,
        "action_type": action_type,
        "payload": copy.deepcopy(payload),
        "result": copy.deepcopy(result),
        "at_ms": at_ms,
        "prev_hash": prev_hash,
        "hash": sha256_hex(prev_hash + body),
    }
    rows.append(row)
    return row


def _simulate_logged_session(
    *,
    seed: int = 42,
    mode: str = "4P",
    difficulty: str = "normal",
    include_wrong_wire: bool = False,
    include_wrong_otp: bool = False,
    include_override: bool = False,
    include_overheat: bool = False,
    end_reason: str = "completed",
    base_ms: int = 1_780_310_000_000,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Build a synthetic realistic session dict, initial_state, and hash-chained events."""
    initial = generate_valid_state(seed=seed, mode=mode, difficulty=difficulty)
    if mode == "4P" and "environment" in initial:
        cfg = environment.get_env_config(difficulty)
        initial["environment"]["heat"]["at_ms"] = base_ms
        initial["environment"]["next_event_ms"] = environment.next_event_ms(
            initial["environment"], cfg
        )
    else:
        base_ms = 0

    duration_ms = projector.compute_duration_ms(mode, difficulty)
    expires_ms = duration_ms
    state = copy.deepcopy(initial)
    rows: list[dict[str, Any]] = []

    _append_sim_row(
        rows,
        role="",
        action_type="game_started",
        payload={
            "mode": mode,
            "difficulty": difficulty,
            "duration_ms": duration_ms,
            "expires_ms": expires_ms,
            **({"at_ms": base_ms} if mode == "4P" else {}),
        },
        result={"expires_at": "2026-06-01T12:10:00+00:00"},
        at_ms=0,
    )

    def _step(role: str, action: str, payload: dict[str, Any], rel_t: int) -> None:
        nonlocal state, expires_ms
        ctx = ActionContext(
            now_ms=base_ms + rel_t,
            started_ms=base_ms,
            mode=mode,
            difficulty=difficulty,
        )
        state, prep = rules.prepare(state, ctx)
        for ev in prep:
            ev_rel = max(0, int(ev["at_ms"]) - base_ms)
            _append_sim_row(
                rows,
                role="",
                action_type=ev["type"],
                payload=dict(ev),
                result={"at_ms": ev["at_ms"]},
                at_ms=ev_rel,
            )
        state, fb = rules.apply(role, action, payload, state, ctx=ctx)
        log_action = (
            {
                "set_power": "power_set",
                "toggle_vent": "vent_toggled",
                "override": "override_used",
            }.get(action, action)
            if mode == "4P"
            else action
        )
        log_payload = dict(payload)
        log_result = dict(fb)
        applied_s = 0
        if action == "override":
            applied_s = int(fb["bonus_s"])
            log_result["applied_s"] = applied_s
            log_payload = {"bonus_s": applied_s}
        elif mode == "4P" and action == "set_power":
            log_payload = {"comms": fb["comms"], "vault": fb["vault"]}
        elif mode == "4P" and action == "toggle_vent":
            log_payload = {"vent": fb["vent"], "open": fb["open"]}
        if mode == "4P":
            log_payload["at_ms"] = base_ms + rel_t

        state, post = rules.prepare(state, ctx)
        _append_sim_row(
            rows,
            role=role,
            action_type=log_action,
            payload=log_payload,
            result=log_result,
            at_ms=rel_t,
        )
        if action == "override":
            expires_ms += applied_s * 1000
            state.setdefault("meta", {})["extended_seconds"] = (
                int(state.get("meta", {}).get("extended_seconds", 0)) + applied_s
            )
            _append_sim_row(
                rows,
                role="",
                action_type="deadline_extended",
                payload={
                    "seconds": applied_s,
                    "delta_ms": applied_s * 1000,
                    "expires_ms": expires_ms,
                    "reason": "override",
                },
                result={"expires_at": "extended"},
                at_ms=rel_t,
            )
        for ev in post:
            ev_rel = max(0, int(ev["at_ms"]) - base_ms)
            _append_sim_row(
                rows,
                role="",
                action_type=ev["type"],
                payload=dict(ev),
                result={"at_ms": ev["at_ms"]},
                at_ms=ev_rel,
            )

    t = 2_000
    if include_overheat and mode == "4P":
        # Let heat climb past 100 (~88.9s at 50/50 normal), wait lockout, then recover
        t = 98_000
    if mode == "4P":
        _step("coordinator", "toggle_vent", {"vent": 1}, t)
        t += 1_500
        _step("coordinator", "toggle_vent", {"vent": 2}, t)
        t += 1_500
        if include_override:
            _step("coordinator", "override", {}, t)
            t += 1_500
        arv = int(initial["secrets"]["env_thresholds"]["auth_reveal_vault"])
        htc = int(initial["secrets"]["env_thresholds"]["hacker_terminal_comms"])
        ov = int(initial["secrets"]["env_thresholds"]["otp_vault"])
        _step("coordinator", "set_power", {"comms": 100 - arv}, t)
        t += 1_500
        _step("coordinator", "set_power", {"comms": min(htc, 100 - ov)}, t)
        t += 1_500

    if end_reason == "timeout":
        _append_sim_row(
            rows,
            role="",
            action_type="game_ended",
            payload={"result": "LOST", "reason": "timeout", "at_ms": expires_ms},
            result={"result": "LOST", "reason": "timeout"},
            at_ms=expires_ms,
        )
        status = "LOST"
    else:
        _step("hacker", "terminal_cmd", {"cmd": "diag"}, t)
        t += 1_500
        _step("hacker", "terminal_cmd", {"cmd": "scan"}, t)
        t += 1_500

        wire_sol = initial["puzzles"]["wires"]["secrets"]["solution"]
        wrong_wires = [
            w["id"]
            for w in initial["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != wire_sol
        ]
        if include_wrong_wire:
            _step("agent", "cut_wire", {"wire_id": wrong_wires[0]}, t)
            t += 1_500

        if end_reason == "strikes":
            for wid in wrong_wires[1 if include_wrong_wire else 0 :]:
                if rules.check_outcome(state) is not None:
                    break
                _step("agent", "cut_wire", {"wire_id": wid}, t)
                t += 1_500
            while rules.check_outcome(state) is None:
                if mode == "4P" and state["puzzles"]["otp"]["auth"]["status"] != "ok":
                    _step("agent", "enter_auth", {"code": "000"}, t)
                else:
                    wrong_code = "0" * initial["puzzles"]["otp"]["public"]["otp_length"]
                    if wrong_code == initial["puzzles"]["otp"]["secrets"]["answer"]:
                        wrong_code = "1" * len(wrong_code)
                    _step("agent", "enter_otp", {"code": wrong_code}, t)
                t += 1_500
            _append_sim_row(
                rows,
                role="",
                action_type="game_ended",
                payload={"result": "LOST", "reason": "strikes", "at_ms": t},
                result={"result": "LOST", "reason": "strikes"},
                at_ms=t,
            )
            status = "LOST"
        else:
            _step("agent", "cut_wire", {"wire_id": wire_sol}, t)
            t += 1_500
            if mode == "4P":
                _step("agent", "enter_auth", {"code": initial["secrets"]["auth_code"]}, t)
                t += 1_500
            if include_wrong_otp:
                wrong_otp = "0" * initial["puzzles"]["otp"]["public"]["otp_length"]
                if wrong_otp == initial["puzzles"]["otp"]["secrets"]["answer"]:
                    wrong_otp = "1" * len(wrong_otp)
                _step("agent", "enter_otp", {"code": wrong_otp}, t)
                t += 1_500
            _step("agent", "enter_otp", {"code": initial["puzzles"]["otp"]["secrets"]["answer"]}, t)
            t += 500
            _append_sim_row(
                rows,
                role="",
                action_type="game_ended",
                payload={"result": "WON", "reason": "completed", "at_ms": t},
                result={"result": "WON", "reason": "completed"},
                at_ms=t,
            )
            status = "WON"

    session_meta = {
        "room_code": "R8TEST",
        "mode": mode,
        "difficulty": difficulty,
        "seed": initial["meta"]["final_seed"],
        "status": status,
        "engine_version": "1",
        "world_state": copy.deepcopy(state),
    }
    return session_meta, initial, rows


def test_replay_collects_post_action_overheat_after_win() -> None:
    base_ms = 1_780_310_000_000
    initial = generate_valid_state(seed=42, mode="4P", difficulty="normal")
    config = environment.get_env_config("normal")
    env = initial["environment"]
    env["heat"] = {"value": 99.2, "at_ms": base_ms}
    env["power"] = {"comms": 20, "vault": 80}
    env["vents"] = [
        {"id": 1, "open": True, "cooldown_until_ms": None},
        {"id": 2, "open": True, "cooldown_until_ms": None},
        {"id": 3, "open": False, "cooldown_until_ms": None},
    ]
    env["next_event_ms"] = environment.next_event_ms(env, config)
    initial["puzzles"]["wires"]["status"] = "solved"
    initial["puzzles"]["otp"]["auth"]["status"] = "ok"
    initial["progress"] = {"solved": 1, "required": 2}

    at_ms = 1_000
    ctx = ActionContext(
        now_ms=base_ms + at_ms,
        started_ms=base_ms,
        mode="4P",
        difficulty="normal",
    )
    state, pre_events = rules.prepare(initial, ctx)
    assert pre_events == []
    payload = {"code": initial["puzzles"]["otp"]["secrets"]["answer"]}
    assert rules.can_perform("agent", "enter_otp", state, ctx=ctx)
    rules.validate_payload("enter_otp", payload, ctx=ctx)
    state, feedback = rules.apply("agent", "enter_otp", payload, state, ctx=ctx)
    state, post_events = rules.prepare(state, ctx)
    assert rules.check_outcome(state) == "WON"
    assert [event["type"] for event in post_events] == ["env_overheat"]

    rows: list[dict[str, Any]] = []
    _append_sim_row(
        rows,
        role="",
        action_type="game_started",
        payload={"mode": "4P", "difficulty": "normal", "at_ms": base_ms},
        result={},
        at_ms=0,
    )
    _append_sim_row(
        rows,
        role="agent",
        action_type="enter_otp",
        payload={**payload, "at_ms": base_ms + at_ms},
        result=feedback,
        at_ms=at_ms,
    )
    for event in post_events:
        _append_sim_row(
            rows,
            role="",
            action_type=event["type"],
            payload=event,
            result={"at_ms": event["at_ms"]},
            at_ms=event["at_ms"] - base_ms,
        )
    _append_sim_row(
        rows,
        role="",
        action_type="game_ended",
        payload={"result": "WON", "reason": "completed", "at_ms": at_ms},
        result={"result": "WON", "reason": "completed"},
        at_ms=at_ms,
    )

    result = replay(
        {"mode": "4P", "difficulty": "normal", "status": "WON"},
        initial,
        rows,
    )
    assert result.problems == []


# ---------------------------------------------------------------------------
# Pure Engine & Verification Tests
# ---------------------------------------------------------------------------


def test_canonical_json_and_sha256() -> None:
    a = {"b": 2, "a": [1, {"d": 4, "c": 3}]}
    b = {"a": [1, {"c": 3, "d": 4}], "b": 2}
    assert canonical_json(a) == canonical_json(b)
    assert canonical_json(a) == '{"a":[1,{"c":3,"d":4}],"b":2}'
    assert len(sha256_hex(canonical_json(a))) == 64


def test_replay_event_summaries_cover_less_common_actions() -> None:
    assert event_summary("", "review_token") == "used review token"
    assert event_summary("", "rescue_start") == "system rescue: started challenge"
    assert event_summary("coordinator", "rescue_support", {"kind": "restart"}) == (
        "coordinator support (restart)"
    )
    assert event_summary("", "custom_event") == "system: custom_event"


@pytest.mark.parametrize(
    "mode,kwargs",
    [
        ("3P", {"include_wrong_wire": True, "include_wrong_otp": True, "end_reason": "completed"}),
        ("3P", {"end_reason": "strikes"}),
        ("3P", {"end_reason": "timeout"}),
        (
            "4P",
            {
                "include_wrong_wire": True,
                "include_wrong_otp": False,
                "include_override": True,
                "include_overheat": True,
                "end_reason": "completed",
            },
        ),
        ("4P", {"include_overheat": True, "end_reason": "strikes"}),
        ("4P", {"end_reason": "timeout"}),
    ],
)
def test_pure_replay_and_verify_zero_problems(mode: str, kwargs: dict[str, Any]) -> None:
    session_meta, initial, events = _simulate_logged_session(seed=42, mode=mode, **kwargs)
    initial_snap = copy.deepcopy(initial)
    events_snap = copy.deepcopy(events)

    res1 = replay(session_meta, initial, events)
    res2 = replay(session_meta, initial, events)

    # Pure & deterministic without mutating inputs
    assert initial == initial_snap
    assert events == events_snap
    assert canonical_json(res1.frames) == canonical_json(res2.frames)
    assert res1.problems == []
    assert canonical_json(res1.final_state) == canonical_json(session_meta["world_state"])

    report = verify_replay(session_meta, events, initial)
    assert report.is_clean
    assert report.chain == "verified"
    assert report.replay == "verified"
    assert report.final_state == "match"
    assert report.regeneration == "match"
    assert report.problems == []

    # Check delta encoding round-trip equals un-delta'd full projections
    roles = roles_for_mode(mode)
    expanded = expand_frame_views(res1.frames, roles)
    assert len(expanded) == len(res1.frames)
    assert set(res1.frames[0]["views"].keys()) == set(roles)
    # Every frame strips timing, version, and server_t
    for views_map in expanded:
        for role_view in views_map.values():
            assert "timing" not in role_view
            assert "version" not in role_view
            if "environment" in role_view:
                assert "server_t" not in role_view["environment"]

    # frame_state matches intermediate checkpoints & end state cleanly
    last_fs = frame_state(res1, len(res1.frames) - 1)
    assert canonical_json(last_fs) == canonical_json(res1.final_state)
    first_fs = frame_state(res1, 0)
    assert canonical_json(first_fs) == canonical_json(initial)


def test_frame_state_past_checkpoint_interval_and_null_at_ms_fallback() -> None:
    session_meta, initial, events = _simulate_logged_session(
        seed=77, mode="4P", end_reason="completed"
    )
    # Pad extra terminal_cmd help actions up to > 30 frames to exercise checkpoint=25 slicing
    base_ms = initial["environment"]["heat"]["at_ms"]
    state = copy.deepcopy(initial)
    rows: list[dict[str, Any]] = []
    _append_sim_row(
        rows,
        role="",
        action_type="game_started",
        payload={"mode": "4P", "difficulty": "normal", "duration_ms": 720000, "expires_ms": 720000},
        result={},
        at_ms=0,
    )
    t = 1_000
    for vent_id in (1, 2):
        ctx = ActionContext(now_ms=base_ms + t, started_ms=base_ms, mode="4P", difficulty="normal")
        state, fb = rules.apply("coordinator", "toggle_vent", {"vent": vent_id}, state, ctx=ctx)
        _append_sim_row(
            rows,
            role="coordinator",
            action_type="vent_toggled",
            payload={"vent": vent_id, "open": fb["open"], "at_ms": base_ms + t},
            result=fb,
            at_ms=t,
        )
        t += 1_000

    for idx in range(30):
        ctx = ActionContext(now_ms=base_ms + t, started_ms=base_ms, mode="4P", difficulty="normal")
        state, prep = rules.prepare(state, ctx)
        for ev in prep:
            _append_sim_row(
                rows,
                role="",
                action_type=ev["type"],
                payload=dict(ev),
                result={"at_ms": ev["at_ms"]},
                at_ms=max(0, int(ev["at_ms"]) - base_ms),
            )
        state, fb = rules.apply("hacker", "terminal_cmd", {"cmd": "help"}, state, ctx=ctx)
        state, post = rules.prepare(state, ctx)
        _append_sim_row(
            rows,
            role="hacker",
            action_type="terminal_cmd",
            payload={"cmd": "help", "at_ms": base_ms + t},
            result=fb,
            at_ms=t if idx != 3 else None,  # type: ignore[arg-type]
        )
        for ev in post:
            _append_sim_row(
                rows,
                role="",
                action_type=ev["type"],
                payload=dict(ev),
                result={"at_ms": ev["at_ms"]},
                at_ms=max(0, int(ev["at_ms"]) - base_ms),
            )
        t += 1_000
    meta = {**session_meta, "status": "LOST", "world_state": state}
    _append_sim_row(
        rows,
        role="",
        action_type="game_ended",
        payload={"result": "LOST", "reason": "timeout", "at_ms": t},
        result={"result": "LOST", "reason": "timeout"},
        at_ms=t,
    )
    res = replay(meta, initial, rows)
    assert len(res.frames) >= 32
    fs27 = frame_state(res, 27)
    assert "secrets" in fs27
    assert "environment" in fs27


def test_regeneration_drift_and_skip_semantics(monkeypatch) -> None:
    session_meta, initial, events = _simulate_logged_session(seed=42, mode="3P")

    def altered_gen(seed: int, mode: str = "3P", difficulty: str = "normal"):
        st = generate_valid_state(seed + 5, mode=mode, difficulty=difficulty)
        st["meta"]["final_seed"] = seed
        return st

    monkeypatch.setattr(replay_engine, "generate_state", altered_gen)
    drift_report = verify_replay(session_meta, events, initial)
    assert drift_report.regeneration == "drift"
    assert drift_report.is_clean  # Warning only, not a failure

    old_engine_meta = {**session_meta, "engine_version": "0.9"}
    skip_report = verify_replay(old_engine_meta, events, initial)
    assert skip_report.regeneration == "skipped"


def test_unlogged_and_late_logged_derived_events() -> None:
    session_meta, initial, events = _simulate_logged_session(
        seed=42, mode="4P", include_overheat=True, end_reason="completed"
    )
    # Missing derived rows trigger synthetic frames and derived_missing_in_log
    stripped_events = [
        ev for ev in events if ev["action_type"] not in ("env_overheat", "env_lockout_end")
    ]
    res = replay(session_meta, initial, stripped_events)
    codes = {p.code for p in res.problems}
    assert "derived_missing_in_log" in codes
    assert any(f["seq"] is None and f["class"] == "derived" for f in res.frames)

    # Late-logged derived event (at exact analytic at_ms, higher seq) verifies via multiset check
    reordered = copy.deepcopy(events)
    oh_idx = next(i for i, e in enumerate(reordered) if e["action_type"] == "env_overheat")
    # Rechain after shifting env_overheat to appear after vent toggle at later seq
    oh_item = reordered.pop(oh_idx)
    reordered.insert(oh_idx + 2, oh_item)
    prev = GENESIS_HASH
    for idx, r in enumerate(reordered, start=1):
        r["seq"] = idx
        r["prev_hash"] = prev
        r["hash"] = sha256_hex(
            prev
            + canonical_json(
                {
                    "seq": r["seq"],
                    "role": r["role"],
                    "action_type": r["action_type"],
                    "payload": r["payload"],
                    "result": r["result"],
                    "at_ms": r["at_ms"],
                }
            )
        )
        prev = r["hash"]
    rep = verify_replay(session_meta, reordered, initial)
    assert rep.is_clean


def test_tamper_detection_specific_problem_codes() -> None:
    session_meta, initial, events = _simulate_logged_session(
        seed=42, mode="4P", include_wrong_wire=True, end_reason="completed"
    )

    # 1. Edit payload / result -> chain_broken & feedback_mismatch
    bad_payload = copy.deepcopy(events)
    cut_idx = next(i for i, e in enumerate(bad_payload) if e["action_type"] == "cut_wire")
    bad_payload[cut_idx]["result"]["result"] = "disarmed"
    rep_res = verify_replay(session_meta, bad_payload, initial)
    assert rep_res.chain == "broken"
    assert any(p["code"] == "chain_broken" for p in rep_res.problems)
    assert any(p["code"] == "feedback_mismatch" for p in rep_res.problems)

    # 2. Delete middle event -> seq_gap + chain_broken
    del_mid = copy.deepcopy(events)
    del del_mid[2]
    rep_mid = verify_replay(session_meta, del_mid, initial)
    assert rep_mid.chain == "broken"
    assert any(p["code"] == "seq_gap" for p in rep_mid.problems)

    # 3. Delete last event -> missing_game_ended & status mismatch
    del_last = copy.deepcopy(events[:-1])
    rep_last = verify_replay(session_meta, del_last, initial)
    assert not rep_last.is_clean
    assert any(p["code"] == "missing_game_ended" for p in rep_last.problems)

    # 4. Reorder at_ms values -> at_ms_out_of_order & chain_broken
    reordered_at = copy.deepcopy(events)
    reordered_at[3]["at_ms"], reordered_at[4]["at_ms"] = (
        reordered_at[4]["at_ms"],
        reordered_at[3]["at_ms"],
    )
    rep_at = verify_replay(session_meta, reordered_at, initial)
    assert rep_at.chain == "broken"
    assert any(p["code"] == "at_ms_out_of_order" for p in rep_at.problems)

    # 5. Edit initial_state -> final_state_mismatch
    bad_init = copy.deepcopy(initial)
    bad_init["strikes"] = 1
    rep_init = verify_replay(session_meta, events, bad_init)
    assert rep_init.final_state == "mismatch"
    assert any(p["code"] == "final_state_mismatch" for p in rep_init.problems)

    # 6. Edit stored world_state -> chain verified, final_state mismatch
    bad_meta = copy.deepcopy(session_meta)
    bad_meta["world_state"]["strikes"] = 99
    rep_ws = verify_replay(bad_meta, events, initial)
    assert rep_ws.chain == "verified"
    assert rep_ws.final_state == "mismatch"
    assert any(p["code"] == "final_state_mismatch" for p in rep_ws.problems)


# ---------------------------------------------------------------------------
# Summary & Highlights Synthetic Boundary Tests
# ---------------------------------------------------------------------------


def test_summary_statistics_boundaries_and_missing_answer_key_safety() -> None:
    # Gap exact boundary: 15_000ms gap INCLUDED, 14_999ms gap EXCLUDED
    frames = [
        {
            "i": 0,
            "seq": 1,
            "at_ms": 0,
            "tag": "system",
            "class": "recorded",
            "event": {
                "role": "",
                "action_type": "game_started",
                "payload": {},
                "result": {},
                "summary": "start",
            },
            "views": {"hacker": {}, "analyst": {}, "agent": {}},
            "deadline_ms": 100_000,
            "strikes": 0,
            "progress": {"solved": 0, "required": 2},
        },
        {
            "i": 1,
            "seq": 2,
            "at_ms": 2_000,
            "tag": "reveal",
            "class": "input",
            "event": {
                "role": "hacker",
                "action_type": "terminal_cmd",
                "payload": {"cmd": "diag"},
                "result": {},
                "summary": "diag",
            },
            "views": {},
            "deadline_ms": 100_000,
            "strikes": 0,
            "progress": {"solved": 0, "required": 2},
        },
        {
            "i": 2,
            "seq": 3,
            "at_ms": 16_999,  # diff = 14_999 -> NOT a gap
            "tag": "strike",
            "class": "input",
            "event": {
                "role": "agent",
                "action_type": "cut_wire",
                "payload": {"wire_id": 1},
                "result": {"result": "wrong"},
                "summary": "cut #1 wrong",
            },
            "views": {},
            "deadline_ms": 100_000,
            "strikes": 1,
            "progress": {"solved": 0, "required": 2},
        },
        {
            "i": 3,
            "seq": 4,
            "at_ms": 31_999,  # diff = 15_000 -> EXACT gap boundary
            "tag": "solve",
            "class": "input",
            "event": {
                "role": "agent",
                "action_type": "cut_wire",
                "payload": {"wire_id": 2},
                "result": {"result": "disarmed"},
                "summary": "cut #2 ok",
            },
            "views": {},
            "deadline_ms": 100_000,
            "strikes": 1,
            "progress": {"solved": 1, "required": 2},
        },
        {
            "i": 4,
            "seq": 5,
            "at_ms": 90_001,  # 9999ms left -> both near_miss (<10s) and clutch_win (<10% of 100s)
            "tag": "solve",
            "class": "input",
            "event": {
                "role": "agent",
                "action_type": "enter_otp",
                "payload": {"code": "1234"},
                "result": {"result": "accepted"},
                "summary": "otp ok",
            },
            "views": {},
            "deadline_ms": 100_000,
            "strikes": 1,
            "progress": {"solved": 2, "required": 2},
        },
        {
            "i": 5,
            "seq": 6,
            "at_ms": 90_002,
            "tag": "system",
            "class": "recorded",
            "event": {
                "role": "",
                "action_type": "game_ended",
                "payload": {"result": "WON", "reason": "completed"},
                "result": {"result": "WON", "reason": "completed"},
                "summary": "WON",
            },
            "views": {},
            "deadline_ms": 100_000,
            "strikes": 1,
            "progress": {"solved": 2, "required": 2},
        },
    ]
    meta = {"mode": "3P", "status": "WON", "reason": "completed", "original_duration_ms": 100_000}
    summary = compute_summary(
        meta, frames, answer_key={}, final_state={"strikes": 1, "max_strikes": 3}
    )

    gaps = summary["communication_gaps"]
    assert any(
        g["start_ms"] == 16_999 and g["end_ms"] == 31_999 and g["estimated"] is True for g in gaps
    )
    assert not any(g["start_ms"] == 2_000 and g["end_ms"] == 16_999 for g in gaps)
    assert summary["modules"]["wires"]["decision_latency_ms"] == 29_999
    assert len(summary["mistakes"]) == 1
    assert "cut wrong wire #1" in summary["mistakes"][0]["explanation"].lower()

    highlights = compute_highlights(meta, frames, summary)
    kinds = [h["kind"] for h in highlights]
    assert "first_action" in kinds
    assert "strike" in kinds
    assert "solve" in kinds
    assert "near_miss" in kinds
    assert "clutch_win" in kinds
    assert "final" in kinds
    assert len({(h["i"], h["kind"]) for h in highlights}) == len(highlights)


def test_offline_export_verification_and_replay_security_guards() -> None:
    session_meta, initial, events = _simulate_logged_session(
        seed=42, mode="4P", end_reason="completed"
    )
    export_obj = {
        "meta": {k: v for k, v in session_meta.items() if k != "world_state"},
        "initial_state": initial,
        "raw_events": events,
        "final_world_state": session_meta["world_state"],
    }
    report = verify_export_payload(export_obj)
    assert report.is_clean

    # Template & JS static security assertions: no x-html, no .act(, no replay JS in play/spectate
    for directory, pattern in (
        (ROOT / "templates" / "replay", "*.html"),
        (ROOT / "templates" / "shared" / "panes", "*.html"),
        (ROOT / "static" / "js" / "halftruth" / "replay", "*.js"),
    ):
        for p in directory.glob(pattern):
            text = p.read_text(encoding="utf-8")
            assert "x-html" not in text, f"Forbidden x-html in {p}"
            assert ".act(" not in text, f"Forbidden .act( in {p}"

    for p in (
        ROOT / "templates" / "game" / "play.html",
        ROOT / "templates" / "spectate" / "dashboard.html",
    ):
        text = p.read_text(encoding="utf-8")
        assert "replay/boot.js" not in text
        assert "replay/store.js" not in text


def test_4p_summary_stats_templates_and_200_event_gzip_budget() -> None:
    import gzip

    from django.template.loader import render_to_string

    session_meta, initial, events = _simulate_logged_session(
        seed=42,
        mode="4P",
        include_wrong_wire=True,
        include_override=True,
        include_overheat=True,
        end_reason="completed",
    )
    res = replay(session_meta, initial, events)
    ak = build_answer_key(res.final_state)
    summary = compute_summary(
        {
            **session_meta,
            "reason": "completed",
            "original_duration_ms": res.deadline_segments[0]["to_ms"],
        },
        res.frames,
        ak,
        res.final_state,
        res.deadline_segments,
    )
    env_s = summary["environment"]
    assert env_s is not None
    assert env_s["peak_heat"] == 100.0
    assert env_s["overheats"] == 1
    assert env_s["total_lockout_ms"] == 8_000
    assert env_s["override_used"]["used"] is True
    assert env_s["vents_toggled"] == 2
    assert env_s["coordinator_actions"] == 5
    assert env_s["vault_above_auth_ms"] > 0

    # Shared pane templates render cleanly for both Judge and Replay without extra syntax errors
    for pane_name in ("hacker", "analyst", "agent", "coordinator"):
        judge_html = render_to_string(
            f"shared/panes/_pane_{pane_name}.html",
            {"pane_store": "$store.judge"},
        )
        replay_html = render_to_string(
            f"shared/panes/_pane_{pane_name}.html",
            {"pane_store": "$store.replay"},
        )
        assert "$store.judge." in judge_html
        assert "$store.replay." in replay_html
        assert "$store.judge" not in replay_html

    viewer_html = render_to_string(
        "replay/view.html",
        {
            "room_code": "R8TEST",
            "bootstrap": {
                "roomCode": "R8TEST",
                "dataUrl": "/replay/R8TEST/data.json",
                "frameUrlTemplate": "/replay/R8TEST/frame/{i}.json",
                "exportUrl": "/replay/R8TEST/export.json",
            },
        },
    )
    assert "ht-replay-bootstrap" in viewer_html
    assert "$store.replay" in viewer_html

    # 200-event 4P bundle stays strictly under 300 KB gzipped
    sim_200_init = copy.deepcopy(initial)
    base_ms = sim_200_init["environment"]["heat"]["at_ms"]
    st = copy.deepcopy(sim_200_init)
    ev_200: list[dict[str, Any]] = []
    _append_sim_row(
        ev_200,
        role="",
        action_type="game_started",
        payload={"mode": "4P", "difficulty": "normal", "duration_ms": 720000, "expires_ms": 720000},
        result={},
        at_ms=0,
    )
    t = 1_000
    for idx in range(198):
        ctx = ActionContext(now_ms=base_ms + t, started_ms=base_ms, mode="4P", difficulty="normal")
        if idx < 2:
            st, fb = rules.apply("coordinator", "toggle_vent", {"vent": idx + 1}, st, ctx=ctx)
            _append_sim_row(
                ev_200,
                role="coordinator",
                action_type="vent_toggled",
                payload={"vent": idx + 1, "open": fb["open"], "at_ms": base_ms + t},
                result=fb,
                at_ms=t,
            )
        elif idx % 4 != 0:
            comms_val = 65 + ((idx % 3) * 5)
            st, fb = rules.apply("coordinator", "set_power", {"comms": comms_val}, st, ctx=ctx)
            _append_sim_row(
                ev_200,
                role="coordinator",
                action_type="power_set",
                payload={"comms": fb["comms"], "vault": fb["vault"], "at_ms": base_ms + t},
                result=fb,
                at_ms=t,
            )
        else:
            st, fb = rules.apply("hacker", "terminal_cmd", {"cmd": "help"}, st, ctx=ctx)
            _append_sim_row(
                ev_200,
                role="hacker",
                action_type="terminal_cmd",
                payload={"cmd": "help", "at_ms": base_ms + t},
                result=fb,
                at_ms=t,
            )
        st, _ = rules.prepare(st, ctx)
        t += 1_500
    _append_sim_row(
        ev_200,
        role="",
        action_type="game_ended",
        payload={"result": "LOST", "reason": "timeout", "at_ms": t},
        result={"result": "LOST", "reason": "timeout"},
        at_ms=t,
    )
    res_200 = replay({**session_meta, "status": "LOST", "world_state": st}, sim_200_init, ev_200)
    assert len(res_200.frames) == 200
    gz_bytes = gzip.compress(json.dumps({"frames": res_200.frames}).encode("utf-8"))
    assert len(gz_bytes) < 300 * 1024
