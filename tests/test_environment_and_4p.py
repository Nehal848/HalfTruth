"""Phase 7 tests: environment physics, determinism, 4P gating, leaks, supervisor, 3P regression."""

import asyncio
import copy
import json
import random
import threading
from datetime import timedelta
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.test import Client
from django.utils import timezone
from freezegun import freeze_time

from apps.game import consumers as game_consumers_mod
from apps.game import environment, projector, rules
from apps.game.bot import _competent_next_step, play_state_with_bot
from apps.game.broadcast import build_answer_key
from apps.game.events import derive_event_tag
from apps.game.generator import generate_state, generate_valid_state
from apps.game.management.commands.run_supervisor import run_environment_sweep
from apps.game.models import GameEventLog, GameSession
from apps.game.pipeline import ActionError, process_action
from apps.game.puzzles.base import ActionContext, InvalidPayload, RuleError, UnknownAction
from apps.game.validator import (
    _FORBIDDEN_ENV_KEYS,
    _prune_benign_numeric_fields,
    _walk_keys,
    validate_state,
)
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from config.asgi import application

WS_ORIGIN = (b"origin", b"http://localhost:8000")


# ---------------------------------------------------------------------------
# Pure Unit Tests (Environment, Physics, Determinism, Rules, 3P Regression)
# ---------------------------------------------------------------------------


def test_rate_per_s_and_heat_at_clamping() -> None:
    cfg = environment.get_env_config("normal")
    env = environment.init_environment(random.Random(1), cfg)

    # 50/50 split, 0 vents: 0.5 + 0.8 * 0.5 = 0.9/s
    assert environment.rate_per_s(env, cfg) == pytest.approx(0.9)
    assert environment.heat_at(env, cfg, 0) == pytest.approx(20.0)
    assert environment.heat_at(env, cfg, 10_000) == pytest.approx(29.0)
    assert environment.heat_at(env, cfg, 200_000) == pytest.approx(100.0)

    # Open 2 vents and 80 comms / 20 vault: 0.5 + 0.8 * 0.2 - 1.1 = -0.44/s (cools & clamps at 0)
    env["power"] = {"comms": 80, "vault": 20}
    env["vents"][0]["open"] = True
    env["vents"][1]["open"] = True
    assert environment.rate_per_s(env, cfg) == pytest.approx(-0.44)
    assert environment.heat_at(env, cfg, 100_000) == pytest.approx(0.0)


def test_settle_exact_crossing_strike_lockout_and_reset() -> None:
    cfg = environment.get_env_config("normal")
    state = generate_state(seed=77, mode="4P", difficulty="normal")
    snap_before = copy.deepcopy(state)

    # Rate = 0.9/s, start = 20, overheat at 100 -> 80 / 0.9 * 1000 = 88888.89 -> t* = 88889ms
    expected_t_star = 88889
    s1, evs1 = environment.settle(state, cfg, expected_t_star - 1)
    assert state == snap_before
    assert evs1 == []
    assert s1["strikes"] == 0

    s2, evs2 = environment.settle(state, cfg, expected_t_star)
    assert len(evs2) == 1
    assert evs2[0]["type"] == "env_overheat"
    assert evs2[0]["at_ms"] == expected_t_star
    assert s2["strikes"] == 1
    assert s2["environment"]["heat"] == {"value": float(cfg["reset_to"]), "at_ms": expected_t_star}
    lockout_end = expected_t_star + int(cfg["lockout_s"] * 1000)
    assert s2["environment"]["lockout_until_ms"] == lockout_end

    # Advancing past lockout clears lockout and emits env_lockout_end at exact lockout_end
    s3, evs3 = environment.settle(s2, cfg, lockout_end)
    assert len(evs3) == 1
    assert evs3[0] == {"type": "env_lockout_end", "at_ms": lockout_end}
    assert s3["environment"]["lockout_until_ms"] is None


def test_settle_chained_overheats_long_gap_iteration_guard() -> None:
    cfg = environment.get_env_config("normal")
    state = generate_state(seed=10, mode="4P", difficulty="normal")
    # Synthetic high max_strikes lets settle exercise the full 50-iteration guard cleanly
    state["max_strikes"] = 100

    final_state, events = environment.settle(state, cfg, 10_000_000)
    assert len(events) == environment.MAX_SETTLE_ITERATIONS
    assert final_state["strikes"] == 25  # 25 overheat + 25 lockout_end = 50 events


def test_environment_terminal_and_non_rising_edges(monkeypatch) -> None:
    cfg = environment.get_env_config("normal")
    with pytest.raises(ValueError, match="Unsupported difficulty"):
        environment.get_env_config("unknown")

    legacy_state = {"strikes": 0}
    unchanged, events = environment.settle(legacy_state, cfg, 1000)
    assert unchanged == legacy_state
    assert events == []

    exhausted = generate_state(seed=17, mode="4P", difficulty="normal")
    exhausted["strikes"] = exhausted["max_strikes"]
    exhausted["environment"]["next_event_ms"] = 1234
    terminal, events = environment.settle(exhausted, cfg, 5000)
    assert events == []
    assert terminal["environment"]["next_event_ms"] is None
    assert exhausted["environment"]["next_event_ms"] == 1234

    cooling = environment.init_environment(random.Random(3), cfg)
    cooling["power"] = {"comms": 80, "vault": 20}
    cooling["vents"][0]["open"] = True
    cooling["vents"][1]["open"] = True
    cooling["lockout_until_ms"] = 5000
    assert environment.rate_per_s(cooling, cfg) < 0
    assert environment.next_event_ms(cooling, cfg) == 5000
    assert environment.heat_at(
        {**cooling, "heat": {"value": 120, "at_ms": 2000}}, cfg, 1000
    ) == pytest.approx(100)
    assert environment.is_locked_out(cooling, 4999)
    assert not environment.is_locked_out(cooling, 5000)
    assert not environment.is_locked_out({**cooling, "lockout_until_ms": None}, 1000)

    missing_vent = {"environment": copy.deepcopy(cooling)}
    missing_vent["environment"]["vents"] = []
    with pytest.raises(InvalidPayload, match="Unknown vent 1"):
        environment.toggle_vent(missing_vent, 1, cfg, 5000)

    monkeypatch.setattr(environment, "_EVALUATORS", [])
    assert environment.compute_environment({"meta": {}}) == {}

    state = generate_state(seed=29, mode="4P", difficulty="normal")
    state["environment"]["heat"]["at_ms"] = 0
    started_at = timezone.now()
    environment.compute_environment(state, started_at=started_at)
    assert state["environment"]["heat"]["at_ms"] == 0


def test_settle_idempotency_immutability_and_step_granularity_invariance() -> None:
    cfg = environment.get_env_config("normal")
    initial = generate_state(seed=33, mode="4P", difficulty="normal")
    final_ms = (
        145_000  # crosses 1st overheat (~88.9s), lockout (~96.9s), and 2nd overheat (~138.9s)
    )

    one_shot_state, one_shot_events = environment.settle(initial, cfg, final_ms)
    # Calling settle twice at same now_ms is strictly idempotent
    idem_state, idem_events = environment.settle(one_shot_state, cfg, final_ms)
    assert idem_events == []
    assert idem_state == one_shot_state

    # Settling in fine 250ms steps matches single-shot identically (state + events)
    step_state = copy.deepcopy(initial)
    step_events: list[dict[str, Any]] = []
    for t in range(250, final_ms + 1, 250):
        step_state, batch = environment.settle(step_state, cfg, t)
        step_events.extend(batch)

    assert step_events == one_shot_events
    assert step_state == one_shot_state


def test_environment_action_helpers_bounds_and_errors() -> None:
    cfg = environment.get_env_config("normal")
    state = generate_state(seed=12, mode="4P", difficulty="normal")

    # Power validation
    for bad in (15, 85, 52, "50", True):
        with pytest.raises(InvalidPayload):
            environment.set_power(state, bad, cfg, 1000)

    s1, fb1 = environment.set_power(state, 65, cfg, 5000)
    assert fb1 == {"comms": 65, "vault": 35}
    assert s1["environment"]["heat"]["at_ms"] == 5000
    assert s1["environment"]["power"] == {"comms": 65, "vault": 35}

    # Vent toggling, cooldown, and open-vent limit
    with pytest.raises(InvalidPayload):
        environment.toggle_vent(s1, 4, cfg, 6000)

    s2, fb_v1 = environment.toggle_vent(s1, 1, cfg, 6000)
    assert fb_v1["open"] is True
    with pytest.raises(RuleError) as exc_cd:
        environment.toggle_vent(s2, 1, cfg, 7000)
    assert exc_cd.value.code == "vent_cooldown"

    s3, _ = environment.toggle_vent(s2, 2, cfg, 8000)
    with pytest.raises(RuleError) as exc_lim:
        environment.toggle_vent(s3, 3, cfg, 9000)
    assert exc_lim.value.code == "vent_limit"

    # Closing an open vent after cooldown is allowed
    s4, fb_close = environment.toggle_vent(s3, 1, cfg, 20000)
    assert fb_close["open"] is False

    # Override: unsafe above override_max_heat_to_use, usable once below
    hot_state = copy.deepcopy(s4)
    hot_state["environment"]["heat"] = {
        "value": float(cfg["override_max_heat_to_use"]),
        "at_ms": 21000,
    }
    with pytest.raises(RuleError) as exc_unsafe:
        environment.override(hot_state, cfg, 21000)
    assert exc_unsafe.value.code == "override_unsafe"

    cool_state = copy.deepcopy(s4)
    cool_state["environment"]["heat"] = {"value": 30.0, "at_ms": 21000}
    s5, fb_ovr = environment.override(cool_state, cfg, 21000)
    assert fb_ovr["bonus_s"] == cfg["override_bonus_s"]
    assert s5["environment"]["override"]["available"] is False
    assert s5["environment"]["heat"]["value"] == pytest.approx(30.0 + cfg["override_heat"])

    with pytest.raises(RuleError) as exc_used:
        environment.override(s5, cfg, 22000)
    assert exc_used.value.code == "override_used"


def test_threshold_generation_constraints_1000_seeds() -> None:
    for idx in range(1000):
        diff = ("easy", "normal", "hard")[idx % 3]
        st = generate_state(seed=1 + idx, mode="4P", difficulty=diff)
        t = st["secrets"]["env_thresholds"]
        assert t["hacker_terminal_comms"] in (40, 45, 50, 55)
        assert t["otp_vault"] in (40, 45, 50, 55)
        assert t["auth_reveal_vault"] in (60, 65, 70, 75)
        assert t["hacker_terminal_comms"] + t["otp_vault"] <= 100
        code = st["secrets"]["auth_code"]
        assert isinstance(code, str) and len(code) == 3 and code.isdigit()


def test_4p_projection_whitelist_and_strict_no_leaks() -> None:
    state = generate_valid_state(seed=42, mode="4P", difficulty="normal")
    t = state["secrets"]["env_thresholds"]
    auth_code = state["secrets"]["auth_code"]
    cfg = environment.get_env_config("normal")

    for role in ("hacker", "agent", "analyst"):
        proj = projector.project(state, role)
        keys = _walk_keys(proj)
        assert not (
            keys & _FORBIDDEN_ENV_KEYS
        ), f"Leaked env keys to {role}: {keys & _FORBIDDEN_ENV_KEYS}"
        pruned_str = json.dumps(_prune_benign_numeric_fields(proj))
        assert auth_code not in json.dumps(proj)
        if role != "analyst":
            assert "ops_manual" not in proj
            for tv in (t["hacker_terminal_comms"], t["otp_vault"], t["auth_reveal_vault"]):
                assert str(tv) not in pruned_str

    # Analyst gets ops_manual with exact 3 thresholds and NO ENV_CONFIG rate numbers
    anl = projector.project(state, "analyst")
    assert anl["ops_manual"]["thresholds"] == t
    manual_blob = json.dumps(anl["ops_manual"])
    for forbidden_cfg_key in (
        "vent_cooldown_s",
        "reset_to",
        "action_heat",
        "base_rate",
        "vault_rate",
    ):
        assert forbidden_cfg_key not in manual_blob

    # Coordinator gets auth_code ONLY when vault >= auth_reveal_vault
    coord_default = projector.project(state, "coordinator")
    assert coord_default["environment"]["auth_code"] is None
    assert coord_default["environment"]["auth_locked"] is True
    assert auth_code not in json.dumps(coord_default)
    assert "ops_manual" not in coord_default

    boosted_state, _ = environment.set_power(state, 100 - t["auth_reveal_vault"], cfg, 1000)
    coord_boosted = projector.project(boosted_state, "coordinator")
    assert coord_boosted["environment"]["auth_code"] == auth_code
    assert coord_boosted["environment"]["auth_locked"] is False

    # Judge view, answer key, events, and collect_secret_values
    key = build_answer_key(state)
    assert key["coordinator"]["auth_code"] == auth_code
    assert key["coordinator"]["thresholds"] == t
    assert len(key["coordinator"]["power_plan"]) == 2
    secrets_map = projector.collect_secret_values(state)
    assert auth_code in secrets_map["coordinator"]
    assert str(t["auth_reveal_vault"]) in secrets_map["analyst_thresholds"]
    assert "50" in secrets_map["coordinator_env"]

    for ev_name in (
        "power_set",
        "vent_toggled",
        "override_used",
        "env_overheat",
        "env_lockout_end",
    ):
        assert derive_event_tag(ev_name, {}, {}) == "env"


def test_4p_rules_gating_auth_lockout_and_no_heat_on_reject() -> None:
    state = generate_valid_state(seed=77, mode="4P", difficulty="normal")
    t = state["secrets"]["env_thresholds"]
    auth_code = state["secrets"]["auth_code"]
    otp_ans = state["puzzles"]["otp"]["secrets"]["answer"]
    cfg = environment.get_env_config("normal")

    # 3P mode raises UnknownAction on 4P-only actions
    s_3p = generate_state(seed=77, mode="3P", difficulty="normal")
    for act in ("set_power", "toggle_vent", "override", "enter_auth"):
        with pytest.raises(UnknownAction):
            rules.apply("coordinator" if act != "enter_auth" else "agent", act, {}, s_3p)

    # Low comms rejects terminal diag/scan without adding heat (help remains allowed)
    low_comms_state, _ = environment.set_power(state, 20, cfg, 1000)
    heat_before = low_comms_state["environment"]["heat"]["value"]
    ctx = ActionContext(now_ms=1000, started_ms=0, mode="4P", difficulty="normal")
    with pytest.raises(RuleError) as exc_comms:
        rules.apply("hacker", "terminal_cmd", {"cmd": "diag"}, low_comms_state, ctx=ctx)
    assert exc_comms.value.code == "insufficient_power"
    assert exc_comms.value.feedback == {"subsystem": "comms"}
    assert low_comms_state["environment"]["heat"]["value"] == heat_before

    s_help, fb_help = rules.apply(
        "hacker", "terminal_cmd", {"cmd": "help"}, low_comms_state, ctx=ctx
    )
    assert "commands" in fb_help
    assert s_help["environment"]["heat"]["value"] == pytest.approx(heat_before + cfg["action_heat"])

    # Low vault rejects enter_auth & enter_otp without adding heat
    low_vault_state, _ = environment.set_power(state, 80, cfg, 1000)
    hv = low_vault_state["environment"]["heat"]["value"]
    for act in ("enter_auth", "enter_otp"):
        with pytest.raises(RuleError) as exc_v:
            rules.apply(
                "agent",
                act,
                {"code": "123" if act == "enter_auth" else otp_ans},
                low_vault_state,
                ctx=ctx,
            )
        assert exc_v.value.code == "insufficient_power"
        assert exc_v.value.feedback == {"subsystem": "vault"}
    assert low_vault_state["environment"]["heat"]["value"] == hv

    # High vault -> enter_otp still requires auth first
    good_vault, _ = environment.set_power(state, 100 - t["otp_vault"], cfg, 1000)
    with pytest.raises(RuleError) as exc_auth:
        rules.apply("agent", "enter_otp", {"code": otp_ans}, good_vault, ctx=ctx)
    assert exc_auth.value.code == "auth_required"

    # Wrong auth gives strike with no hint and adds action_heat
    bad_code = "000" if auth_code != "000" else "111"
    s_bad_auth, fb_bad = rules.apply("agent", "enter_auth", {"code": bad_code}, good_vault, ctx=ctx)
    assert fb_bad == {"result": "rejected"}
    assert s_bad_auth["strikes"] == 1
    assert s_bad_auth["environment"]["heat"]["value"] > good_vault["environment"]["heat"]["value"]

    # Right auth sets auth.status == "ok" and allows OTP to succeed
    s_authed, fb_ok = rules.apply("agent", "enter_auth", {"code": auth_code}, s_bad_auth, ctx=ctx)
    assert fb_ok == {"result": "accepted"}
    assert s_authed["puzzles"]["otp"]["auth"]["status"] == "ok"
    s_otp, fb_otp = rules.apply("agent", "enter_otp", {"code": otp_ans}, s_authed, ctx=ctx)
    assert fb_otp == {"result": "accepted"}
    assert s_otp["puzzles"]["otp"]["status"] == "solved"

    # During lockout, Hacker/Agent blocked with system_locked while Coordinator works
    locked_state = copy.deepcopy(s_authed)
    locked_state["environment"]["lockout_until_ms"] = 10_000
    locked_ctx = ActionContext(now_ms=4_000, started_ms=0, mode="4P", difficulty="normal")
    for r, act, pl in (
        ("hacker", "terminal_cmd", {"cmd": "help"}),
        ("agent", "cut_wire", {"wire_id": 1}),
    ):
        with pytest.raises(RuleError) as exc_lock:
            rules.apply(r, act, pl, locked_state, ctx=locked_ctx)
        assert exc_lock.value.code == "system_locked"
        assert exc_lock.value.feedback == {"lockout_remaining_ms": 6000}

    s_coord, fb_coord = rules.apply(
        "coordinator", "set_power", {"comms": 55}, locked_state, ctx=locked_ctx
    )
    assert fb_coord == {"comms": 55, "vault": 45}
    assert s_coord["environment"]["heat"]["at_ms"] == 4000


def test_broken_4p_variants_rejected_by_validator(settings, monkeypatch) -> None:
    valid = generate_valid_state(seed=42, mode="4P", difficulty="normal")
    assert validate_state(valid).passed is True

    # Auth code leaked into Agent wire colour
    leak_auth = copy.deepcopy(valid)
    leak_auth["puzzles"]["wires"]["hidden"]["agent"]["wires"][0][
        "colour"
    ] = f"red-{valid['secrets']['auth_code']}"
    rep1 = validate_state(leak_auth)
    assert not rep1.passed and not rep1.checks["no_single_role_solvability"]

    # Thresholds leaked in Hacker projection (e.g., buggy projector leaking ops_manual / threshold)
    orig_project = projector.project

    def leaky_project(st, role, **kwargs):
        res = orig_project(st, role, **kwargs)
        if role == "hacker":
            res["leaked_threshold"] = st["secrets"]["env_thresholds"]["auth_reveal_vault"]
        return res

    with monkeypatch.context() as mp:
        mp.setattr(projector, "project", leaky_project)
        rep2 = validate_state(valid)
        assert not rep2.passed and not rep2.checks["no_single_role_solvability"]

    # Impossible threshold sum > 100
    impossible = copy.deepcopy(valid)
    impossible["secrets"]["env_thresholds"]["hacker_terminal_comms"] = 60
    impossible["secrets"]["env_thresholds"]["otp_vault"] = 60
    rep3 = validate_state(impossible)
    assert not rep3.passed and not rep3.checks["difficulty_bounds"]

    # ENV_CONFIG outside +-25% band (replace whole dict so pytest-django restores original cleanly)
    mutated = copy.deepcopy(settings.ENV_CONFIG)
    mutated["normal"]["base_rate"] = round(mutated["normal"]["base_rate"] * 1.5, 2)
    settings.ENV_CONFIG = mutated
    rep4 = validate_state(valid)
    assert not rep4.passed and not rep4.checks["difficulty_bounds"]


def test_3p_golden_projections_and_playthrough_unchanged() -> None:
    state = generate_valid_state(seed=42, mode="3P", difficulty="normal")
    assert "environment" not in state
    assert "auth" not in state["puzzles"]["otp"]
    assert "secrets" not in state
    assert environment.compute_environment(state) == {}

    for role in ("hacker", "analyst", "agent"):
        proj = projector.project(state, role)
        assert "systems" not in proj
        assert "ops_manual" not in proj
        assert "environment" not in proj

    # Snapshot determinism check against fixed seed=42 normal 3P
    anl = projector.project(state, "analyst")
    agt = projector.project(state, "agent")
    assert set(anl["private"].keys()) == {"rulebook", "header_table", "led_table"}
    assert set(agt["private"].keys()) == {"wires", "led", "otp_length", "otp_attempts"}

    end_state, _ = play_state_with_bot(state)
    assert rules.check_outcome(end_state) == "WON"
    assert end_state["strikes"] == 0


# ---------------------------------------------------------------------------
# Integration Tests: Pipeline, Concurrency, Supervisor, Consumers
# ---------------------------------------------------------------------------


def _start_4p_room(
    difficulty: str = "normal",
) -> tuple[GameSession, dict[str, Client], dict[str, Any]]:
    clients = {
        "hacker": Client(),
        "analyst": Client(),
        "agent": Client(),
        "coordinator": Client(),
    }
    keys: dict[str, str] = {}
    for r, cli in clients.items():
        sess = cli.session
        sess["_init"] = r
        sess.save()
        keys[r] = sess.session_key

    session, p_hack = create_room(keys["hacker"], "Alice", mode="4P", difficulty=difficulty)
    _, p_anl = join_room(session.room_code, keys["analyst"], "Bob")
    _, p_agt = join_room(session.room_code, keys["agent"], "Carol")
    _, p_coord = join_room(session.room_code, keys["coordinator"], "Dave")
    participants = {
        "hacker": p_hack,
        "analyst": p_anl,
        "agent": p_agt,
        "coordinator": p_coord,
    }
    for r, part in participants.items():
        claim_role(session, part, r)
        set_ready(session, part, True)
    started = start_game(session, keys["hacker"])
    return started, clients, participants


@pytest.mark.django_db
def test_pipeline_prepare_runs_before_can_perform_and_ends_game_on_overheat() -> None:
    with freeze_time("2026-06-01 12:00:00"):
        session, _, participants = _start_4p_room("normal")
        assert session.env_next_at is not None

        # Pre-seed 2 strikes (max_strikes=3) so next overheat ends game LOST
        ws = copy.deepcopy(session.world_state)
        ws["strikes"] = 2
        session.world_state = ws
        session.save(update_fields=["world_state"])

    # Advance past first overheat (~88.9s) and have Hacker send terminal_cmd help
    with freeze_time("2026-06-01 12:01:30"):
        with pytest.raises(ActionError) as exc:
            process_action(
                session.id, participants["hacker"].id, "terminal_cmd", {"cmd": "help"}, client_seq=1
            )
        assert exc.value.code == "not_active"

    session.refresh_from_db()
    assert session.status == GameSession.Status.LOST
    assert session.world_state["strikes"] == 3
    events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert any(e.action_type == "env_overheat" for e in events)
    assert events[-1].action_type == "game_ended"
    assert events[-1].payload["reason"] == "strikes"


@pytest.mark.django_db
def test_pipeline_nonfatal_prepare_overheat_persists_even_when_action_rejected() -> None:
    with freeze_time("2026-06-01 12:00:00"):
        session, _, participants = _start_4p_room("normal")
        v_start = session.version

    # Advance 89s -> 1st overheat starts 8s lockout -> commit overheat & reject system_locked
    with freeze_time("2026-06-01 12:01:29"):
        with pytest.raises(ActionError) as exc:
            process_action(
                session.id, participants["hacker"].id, "terminal_cmd", {"cmd": "help"}, client_seq=1
            )
        assert exc.value.code == "system_locked"
        assert exc.value.feedback is not None and exc.value.feedback["lockout_remaining_ms"] > 0

    session.refresh_from_db()
    assert session.status == GameSession.Status.ACTIVE
    assert session.version == v_start + 1
    assert session.world_state["strikes"] == 1
    assert GameEventLog.objects.filter(session=session, action_type="env_overheat").count() == 1


@pytest.mark.django_db
def test_pipeline_override_extends_deadline_and_logs_at_ms() -> None:
    with freeze_time("2026-06-01 12:00:00"):
        session, _, participants = _start_4p_room("normal")
        orig_exp = session.expires_at
        res = process_action(
            session.id, participants["coordinator"].id, "override", {}, client_seq=1
        )

    session.refresh_from_db()
    assert res.feedback["applied_s"] == 40
    assert session.expires_at == orig_exp + timedelta(seconds=40)
    assert session.world_state["environment"]["override"]["available"] is False
    ev = GameEventLog.objects.filter(session=session, action_type="override_used").get()
    assert "at_ms" in ev.payload
    assert (
        GameEventLog.objects.filter(session=session, action_type="deadline_extended").count() == 1
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_30_mixed_actions_match_deterministic_log_replay() -> None:
    """30 simultaneous mixed actions leave contiguous seq and log-reproducible environment."""
    with freeze_time("2026-06-01 12:00:00"):
        session, _, participants = _start_4p_room("easy")
        initial_state = copy.deepcopy(session.world_state)
        started_ms = environment.dt_to_ms(session.started_at)

        # Open 2 vents and ensure high comms so all Hacker help/diag calls are legal
        process_action(
            session.id, participants["coordinator"].id, "toggle_vent", {"vent": 1}, client_seq=1
        )
        process_action(
            session.id, participants["coordinator"].id, "toggle_vent", {"vent": 2}, client_seq=2
        )

    from django.db import connections

    n_threads = 30
    barrier = threading.Barrier(n_threads)
    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=5)
            if idx % 3 == 0:
                process_action(
                    session.id,
                    participants["coordinator"].id,
                    "set_power",
                    {"comms": 50 + ((idx % 4) * 5)},
                    client_seq=100 + idx,
                )
            else:
                process_action(
                    session.id,
                    participants["hacker"].id,
                    "terminal_cmd",
                    {"cmd": "help"},
                    client_seq=100 + idx,
                )
        except Exception as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    with freeze_time("2026-06-01 12:00:05"):
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

    assert not errors
    session.refresh_from_db()
    events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))

    # Replay every logged action/env event deterministically through rules.prepare + rules.apply
    replayed = copy.deepcopy(initial_state)
    for ev in events:
        if ev.action_type in ("game_started", "game_ended", "deadline_extended"):
            continue
        at_ms = int(ev.payload["at_ms"])
        ctx = ActionContext(now_ms=at_ms, started_ms=started_ms, mode="4P", difficulty="easy")
        replayed, _ = rules.prepare(replayed, ctx)
        if ev.action_type in ("env_overheat", "env_lockout_end"):
            continue
        action_name = {
            "power_set": "set_power",
            "vent_toggled": "toggle_vent",
            "override_used": "override",
        }.get(ev.action_type, ev.action_type)
        replayed, _ = rules.apply(ev.role, action_name, ev.payload, replayed, ctx=ctx)

    assert replayed["environment"] == session.world_state["environment"]


@pytest.mark.django_db(transaction=True)
def test_supervisor_environment_sweep_concurrent_and_recovery() -> None:
    with freeze_time("2026-06-01 12:00:00"):
        session, _, _ = _start_4p_room("normal")
        first_overheat_at = session.env_next_at
        assert first_overheat_at is not None

    # Concurrent sweep right at overheat time settles once only
    with freeze_time(first_overheat_at):
        barrier = threading.Barrier(2)
        results: list[tuple[int, bool]] = []
        lock = threading.Lock()
        from django.db import connections

        def worker() -> None:
            try:
                barrier.wait(timeout=5)
                res = run_environment_sweep()
                with lock:
                    results.append(res)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert sum(r[1] for r in results) == 1
        assert GameEventLog.objects.filter(session=session, action_type="env_overheat").count() == 1

    # Restart recovery (`run_supervisor --once`) after huge outage ends game LOST ('strikes')
    with freeze_time(first_overheat_at + timedelta(minutes=10)):
        call_command("run_supervisor", "--once")

    session.refresh_from_db()
    assert session.status == GameSession.Status.LOST
    assert session.world_state["strikes"] == session.world_state["max_strikes"]
    end_ev = GameEventLog.objects.filter(session=session, action_type="game_ended").get()
    assert end_ev.payload["reason"] == "strikes"
    assert GameEventLog.objects.filter(session=session, action_type="env_overheat").count() == 3


@pytest.mark.django_db(transaction=True)
async def test_4p_websocket_consumers_isolation_ratelimit_and_full_win(monkeypatch) -> None:
    session, clients, _ = await sync_to_async(_start_4p_room)("normal")
    t = session.world_state["secrets"]["env_thresholds"]
    auth_code = session.world_state["secrets"]["auth_code"]
    secrets_map = projector.collect_secret_values(session.world_state)

    comms: dict[str, WebsocketCommunicator] = {}
    frames: dict[str, list[dict[str, Any]]] = {r: [] for r in clients}
    spec_comm = None

    async def recv_until(comm: WebsocketCommunicator, pred, *, max_frames: int = 40):
        out = []
        for _ in range(max_frames):
            msg = json.loads(await comm.receive_from(timeout=3.0))
            out.append(msg)
            if pred(msg):
                return out
        raise AssertionError(f"Expected frame not seen in {out}")

    try:
        for role, cli in clients.items():
            sk = cli.session.session_key
            comm = WebsocketCommunicator(
                application,
                f"/ws/game/{session.room_code}/",
                headers=[WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())],
            )
            ok, _ = await comm.connect()
            assert ok
            comms[role] = comm
            frames[role].extend(await recv_until(comm, lambda m: m.get("type") == "presence"))

        spec_comm = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_comm.connect()
        assert ok
        spec_init = await recv_until(spec_comm, lambda m: m.get("type") == "judge_snapshot")
        assert spec_init[-1]["answer_key"]["coordinator"]["auth_code"] == auth_code

        await comms["hacker"].send_to(text_data=json.dumps({"type": "sync"}))
        sync_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "state")
        assert sync_frames[-1]["state"]["version"] == session.version

        await comms["hacker"].send_to(text_data=json.dumps({"type": "unsupported"}))
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "unknown_type"

        await comms["hacker"].send_to(
            text_data=json.dumps({"type": "action", "client_seq": True, "action": "cut_wire"})
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "invalid_payload"

        await comms["hacker"].send_to(
            text_data=json.dumps({"type": "action", "action": {}, "payload": []})
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "invalid_payload"

        monkeypatch.setattr(game_consumers_mod, "MAX_ACTIONS_PER_SECOND", 0)
        await comms["hacker"].send_to(
            text_data=json.dumps({"type": "action", "action": "cut_wire", "payload": {}})
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "rate_limited"

        monkeypatch.setattr(game_consumers_mod, "PING_LAST_SEEN_THROTTLE_SECONDS", 0)
        monkeypatch.setattr(game_consumers_mod, "SLOT_REFRESH_THROTTLE_SECONDS", 0)
        await comms["hacker"].send_to(text_data=json.dumps({"type": "ping", "t": 23}))
        ping_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "pong")
        assert ping_frames[-1]["t"] == 23

        await comms["hacker"].send_to(
            text_data=json.dumps({"type": "voice_state", "state": "not-a-state"})
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "invalid_payload"

        await comms["hacker"].send_to(
            text_data=json.dumps({"type": "voice_state", "state": "muted"})
        )
        voice_frames = await recv_until(comms["analyst"], lambda m: m.get("type") == "voice_state")
        assert voice_frames[-1]["role"] == "hacker"
        assert voice_frames[-1]["state"] == "muted"

        await comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "webrtc_offer",
                    "target_role": "coordinator",
                    "sdp": "offer-sdp",
                }
            )
        )
        relay_frames = await recv_until(
            comms["coordinator"], lambda m: m.get("type") == "webrtc_offer"
        )
        assert relay_frames[-1]["sdp"] == "offer-sdp"

        await comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "webrtc_offer",
                    "target_role": "hacker",
                    "sdp": "self-offer",
                }
            )
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "invalid_payload"

        monkeypatch.setattr(game_consumers_mod, "MAX_ICE_PER_SECOND", 1)
        await comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "webrtc_ice",
                    "target_role": "analyst",
                    "candidate": "candidate-1",
                }
            )
        )
        relay_frames = await recv_until(comms["analyst"], lambda m: m.get("type") == "webrtc_ice")
        assert relay_frames[-1]["candidate"] == "candidate-1"
        await comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "webrtc_ice",
                    "target_role": "analyst",
                    "candidate": "candidate-2",
                }
            )
        )
        error_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert error_frames[-1]["code"] == "rate_limited"
        monkeypatch.setattr(game_consumers_mod, "MAX_ACTIONS_PER_SECOND", 100)

        # Rate-limit back-to-back set_power (<400ms)
        await comms["coordinator"].send_to(
            text_data=json.dumps(
                {"type": "action", "action": "set_power", "payload": {"comms": 20}, "client_seq": 1}
            )
        )
        frames["coordinator"].extend(
            await recv_until(comms["coordinator"], lambda m: m.get("type") == "ack")
        )

        await comms["coordinator"].send_to(
            text_data=json.dumps(
                {"type": "action", "action": "set_power", "payload": {"comms": 55}, "client_seq": 2}
            )
        )
        rl_frames = await recv_until(comms["coordinator"], lambda m: m.get("type") == "error")
        assert rl_frames[-1]["code"] == "rate_limited"

        # Hacker gets insufficient_power with comms=20 without leaking threshold number
        await comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "terminal_cmd",
                    "payload": {"cmd": "diag"},
                    "client_seq": 1,
                }
            )
        )
        err_frames = await recv_until(comms["hacker"], lambda m: m.get("type") == "error")
        assert err_frames[-1]["code"] == "insufficient_power"
        assert err_frames[-1]["feedback"] == {"subsystem": "comms"}

        # Play rest of 4P game cleanly over WS
        monkeypatch.setattr(game_consumers_mod, "MAX_ACTIONS_PER_SECOND", 100)
        memory: dict[str, Any] = {}
        latest: dict[str, dict[str, Any]] = {}
        for r in comms:
            state_msgs = [f for f in frames[r] if f.get("type") == "state"]
            latest[r] = state_msgs[-1]["state"]

        for seq in range(10, 40):
            if latest["hacker"]["status"] != "ACTIVE":
                break
            await asyncio.sleep(
                0.45 if latest["coordinator"]["environment"]["auth_code"] is None else 0.05
            )
            step = _competent_next_step(
                latest,
                memory,
                environment.dt_to_ms(timezone.now()),
                500_000,
                "normal",
            )
            assert step is not None
            r = step["role"]
            await comms[r].send_to(
                text_data=json.dumps(
                    {
                        "type": "action",
                        "action": step["action"],
                        "payload": step["payload"],
                        "client_seq": seq,
                    }
                )
            )
            frames[r].extend(
                await recv_until(
                    comms[r], lambda m, s=seq: m.get("type") == "ack" and m.get("client_seq") == s
                )
            )
            for other in comms:
                got = await recv_until(comms[other], lambda m: m.get("type") == "state")
                frames[other].extend(got)
                latest[other] = [x for x in got if x.get("type") == "state"][-1]["state"]

        assert latest["coordinator"]["status"] == "WON"
        assert latest["agent"]["status"] == "WON"

        # Zero leaks across every WebSocket frame received by Hacker / Agent / Analyst / Coordinator
        for role, rframes in frames.items():
            for frame in rframes:
                assert not frame.get("type", "").startswith("judge_")
                if frame.get("type") == "state" and role != "coordinator":
                    st_obj = frame["state"]
                    assert not (_walk_keys(st_obj) & _FORBIDDEN_ENV_KEYS)
                    pruned = json.dumps(_prune_benign_numeric_fields(st_obj))
                    assert auth_code not in pruned
                    if role != "analyst":
                        for tv in (
                            t["hacker_terminal_comms"],
                            t["otp_vault"],
                            t["auth_reveal_vault"],
                        ):
                            assert str(tv) not in pruned
                elif frame.get("type") == "state" and role == "coordinator":
                    assert "ops_manual" not in frame["state"]
                    for val in secrets_map["solution"]:
                        if len(val) >= 4:
                            assert val not in json.dumps(frame)
    finally:
        if spec_comm is not None:
            await spec_comm.disconnect()
        for c in comms.values():
            await c.disconnect()
