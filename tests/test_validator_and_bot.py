"""Validator, 200/1000-seed, team bot, single-role chance, and no-leak tests."""

import copy
import json
import random

import pytest

from apps.game import projector, validator
from apps.game.bot import play_state_with_bot, single_role_guess
from apps.game.generator import generate_valid_state
from apps.game.puzzles import registry
from apps.game.rules import check_outcome
from apps.game.validator import _prune_benign_numeric_fields, validate_state


def test_validator_rejects_broken_puzzles() -> None:
    """Deliberately broken states (leaked secret, single-role solvable) must be rejected."""
    valid = generate_valid_state(seed=10, mode="3P", difficulty="normal")
    assert validate_state(valid).passed is True

    # 1. Leak OTP answer inside Agent's visible wire colour field
    broken_leak = copy.deepcopy(valid)
    broken_leak["puzzles"]["wires"]["hidden"]["agent"]["wires"][0][
        "colour"
    ] = f"red-{broken_leak['puzzles']['otp']['secrets']['answer']}"
    report_leak = validate_state(broken_leak)
    assert report_leak.passed is False
    assert report_leak.checks["no_single_role_solvability"] is False

    # 2. Wires rulebook does not depend on Analyst/Hacker (every rule cuts 'first')
    broken_trivial = copy.deepcopy(valid)
    for rule in broken_trivial["puzzles"]["wires"]["secrets"]["rules"]:
        rule["then"] = "first"
    broken_trivial["puzzles"]["wires"]["secrets"]["solution"] = 1
    report_trivial = validate_state(broken_trivial)
    assert report_trivial.passed is False
    assert report_trivial.checks["role_necessity"] is False


def test_validator_reports_malformed_state_and_solver_failures(monkeypatch) -> None:
    valid = generate_valid_state(seed=11, mode="3P", difficulty="normal")

    unknown_difficulty = copy.deepcopy(valid)
    unknown_difficulty["meta"]["difficulty"] = "unknown"
    report = validate_state(unknown_difficulty)
    assert report.checks["difficulty_bounds"] is False
    assert "Unknown difficulty 'unknown'." in report.reasons

    malformed = copy.deepcopy(valid)
    malformed["max_strikes"] += 1
    malformed["puzzles"]["wires"]["hidden"]["agent"]["wires"].pop()
    malformed["puzzles"]["wires"]["secrets"]["rules"].pop()
    malformed["puzzles"]["otp"]["secrets"]["answer"] = "0000"
    report = validate_state(malformed)
    assert report.checks["difficulty_bounds"] is False
    assert report.checks["unique"] is False

    class FailingPuzzle:
        roles = ("hacker",)

        def solve(self, pstate):
            if pstate["kind"] == "solver":
                raise ValueError("broken solver")
            return [{"role": "hacker", "action": "forced_error", "payload": {}}]

        def is_solved(self, pstate):
            return False

        def alternatives(self, pstate, role, rng, count):
            return [{}]

        def solve_with_hidden(self, pstate, overrides):
            if pstate["kind"] == "rule":
                return frozenset({"same"})
            raise ValueError("broken alternative")

        def project(self, pstate, role):
            return {}

    solver_error = copy.deepcopy(valid)
    solver_error["puzzles"]["test_solver_error"] = {"kind": "solver"}
    solver_error["puzzles"]["test_rule_error"] = {"kind": "rule"}
    solver_error["puzzles"]["unregistered"] = {}
    original_get = registry.get

    def get_test_puzzle(key):
        if key in ("test_solver_error", "test_rule_error"):
            return FailingPuzzle()
        if key == "unregistered":
            return None
        return original_get(key)

    original_apply = validator.rules.apply

    def apply_test_action(role, action, payload, state, **kwargs):
        if action == "forced_error":
            raise validator.rules.RuleError("forced rule failure")
        return original_apply(role, action, payload, state, **kwargs)

    monkeypatch.setattr(registry, "get", get_test_puzzle)
    monkeypatch.setattr(validator.rules, "apply", apply_test_action)
    report = validate_state(solver_error)
    assert report.checks["solvable"] is False
    assert report.checks["role_necessity"] is False
    assert any("Solver raised error" in reason for reason in report.reasons)
    assert any("Solver action failed" in reason for reason in report.reasons)
    assert any("Missing puzzle 'unregistered'" in reason for reason in report.reasons)
    assert any("does not depend on role" in reason for reason in report.reasons)
    assert any("Role necessity check errored" in reason for reason in report.reasons)

    with monkeypatch.context() as mp:
        mp.setattr(registry, "get", lambda key: None if key == "otp" else original_get(key))
        report = validate_state(copy.deepcopy(valid))
    assert report.checks["unique"] is False
    assert "OTP puzzle not registered." in report.reasons

    class OtpDecodePuzzle:
        roles = ()

        def solve(self, pstate):
            return []

        def is_solved(self, pstate):
            return True

        def solve_with_hidden(self, pstate, overrides):
            if overrides:
                return frozenset({"000000"})
            raise ValueError("cannot decode")

        def project(self, pstate, role):
            return {}

    with monkeypatch.context() as mp:
        mp.setattr(
            registry,
            "get",
            lambda key: OtpDecodePuzzle() if key == "otp" else original_get(key),
        )
        report = validate_state(copy.deepcopy(valid))
    assert report.checks["unique"] is False
    assert any("OTP decode failed" in reason for reason in report.reasons)


def test_validator_rejects_incomplete_4p_configuration_and_bot_outcomes(
    monkeypatch, settings
) -> None:
    state = generate_valid_state(seed=19, mode="4P", difficulty="normal")
    settings.ENV_CONFIG = {}
    state["secrets"].pop("env_thresholds")
    monkeypatch.setattr(projector, "project", lambda candidate, role, **kwargs: {"role": role})
    monkeypatch.setattr(projector, "collect_secret_values", lambda candidate: {})
    monkeypatch.setattr(
        validator.rules,
        "apply",
        lambda role, action, payload, candidate, **kwargs: (candidate, {"result": "wrong"}),
    )

    def simulate_with_failures(candidate, coordinator_strategy):
        if coordinator_strategy == "idle":
            return candidate, [], {"outcome": "WON", "reason": "idle", "overheats": 0}
        return (
            {"strikes": candidate["max_strikes"], "max_strikes": candidate["max_strikes"]},
            [],
            {"outcome": "LOST", "reason": "test", "overheats": 2},
        )

    monkeypatch.setattr("apps.game.bot.simulate_4p_with_bot", simulate_with_failures)
    report = validate_state(state)
    assert report.checks["difficulty_bounds"] is False
    assert report.checks["solvable"] is False
    assert report.checks["role_necessity"] is False
    assert any("Missing ENV_CONFIG or ENV_DEFAULTS" in reason for reason in report.reasons)
    assert any("Missing 4P secrets.env_thresholds" in reason for reason in report.reasons)
    assert any("did not win" in reason for reason in report.reasons)
    assert any("exceeded overheat limit" in reason for reason in report.reasons)
    assert any("hit strike limit" in reason for reason in report.reasons)
    assert any("idle Coordinator" in reason for reason in report.reasons)

    settings.ENV_CONFIG = {"normal": {"unexpected": 1}}
    state["secrets"]["env_thresholds"] = {
        "hacker_terminal_comms": 60,
        "otp_vault": 50,
        "auth_reveal_vault": 55,
    }
    report = validate_state(state)
    assert any("Missing ENV_CONFIG key" in reason for reason in report.reasons)
    assert any("Threshold sum" in reason for reason in report.reasons)
    assert any("must be >= 60" in reason for reason in report.reasons)


def test_validator_handles_4p_missing_environment_and_bot_error(monkeypatch) -> None:
    from apps.game import bot

    state = generate_valid_state(seed=23, mode="4P", difficulty="normal")
    missing_environment = {
        "meta": {"mode": "4P", "difficulty": "unknown", "seed": 0},
        "puzzles": {},
        "secrets": {},
        "revealed": {"hacker": {}},
    }
    monkeypatch.setattr(projector, "project", lambda state, role, **kwargs: {"role": role})
    monkeypatch.setattr(projector, "collect_secret_values", lambda state: {})
    report = validate_state(missing_environment)
    assert report.checks["solvable"] is False
    assert any("missing 'environment'" in reason for reason in report.reasons)

    def simulate_with_error(candidate, coordinator_strategy):
        if coordinator_strategy == "competent":
            raise ValueError("simulator failed")
        return candidate, [], {"outcome": "LOST", "reason": "idle", "overheats": 0}

    monkeypatch.setattr(bot, "simulate_4p_with_bot", simulate_with_error)
    report = validate_state(state)
    assert report.checks["solvable"] is False
    assert any("4P team bot raised error" in reason for reason in report.reasons)


def test_validator_and_bot_200_seeds() -> None:
    """CI 200-seed suite: valid generation (< 2 avg attempts), bot 100% win, zero leaks."""
    attempts_list: list[int] = []
    modes = ("3P", "4P")
    difficulties = ("easy", "normal", "hard")

    for i in range(200):
        mode = modes[i % len(modes)]
        difficulty = difficulties[i % len(difficulties)]
        seed = 1000 + i * 17
        state = generate_valid_state(seed, mode=mode, difficulty=difficulty)
        attempts_list.append(state["meta"]["attempts"])

        # Team bot solves with 0 strikes using only projections
        final_state, _ = play_state_with_bot(state)
        assert check_outcome(final_state) == "WON"
        assert final_state["strikes"] == 0

        # No-leak check across roles
        secret_map = projector.collect_secret_values(state)
        roles = (
            ("hacker", "analyst", "agent", "coordinator")
            if mode == "4P"
            else (
                "hacker",
                "analyst",
                "agent",
            )
        )
        for role in roles:
            proj = projector.project(state, role)
            proj_str = json.dumps(proj)
            pruned_str = json.dumps(_prune_benign_numeric_fields(proj))
            for owner, vals in secret_map.items():
                if owner in (role, "solution"):
                    continue
                if owner == "analyst_thresholds":
                    if role == "analyst":
                        continue
                    target_str = pruned_str
                elif owner == "coordinator_env":
                    if role == "coordinator":
                        continue
                    target_str = pruned_str
                elif owner == "hacker_header" and role in ("analyst", "hacker"):
                    continue
                else:
                    target_str = proj_str
                for val in vals:
                    assert val not in target_str
            for sol_val in secret_map["solution"]:
                if len(sol_val) >= 4:
                    assert sol_val not in proj_str

    avg_attempts = sum(attempts_list) / len(attempts_list)
    assert avg_attempts < 2.0


@pytest.mark.slow
def test_validator_1000_seeds_all_modes_and_difficulties() -> None:
    """Full 1,000 seeds x 3 difficulties x 2 modes stress test with avg attempts < 2."""
    attempts_list: list[int] = []
    for mode in ("3P", "4P"):
        for difficulty in ("easy", "normal", "hard"):
            for seed in range(1, 1001):
                state = generate_valid_state(seed, mode=mode, difficulty=difficulty)
                attempts_list.append(state["meta"]["attempts"])

    avg_attempts = sum(attempts_list) / len(attempts_list)
    assert avg_attempts < 2.0


def test_single_role_guesses_cannot_beat_chance() -> None:
    """Over 500 seeds, no single role alone achieves better than chance."""
    rng = random.Random(2026)
    n_seeds = 500
    wire_count = 5  # normal difficulty -> 1/5 = 0.20

    for role in ("hacker", "analyst", "agent"):
        wire_wins = 0
        otp_wins = 0
        for seed in range(5000, 5000 + n_seeds):
            state = generate_valid_state(seed, mode="3P", difficulty="normal")
            # Even with revealed terminal info for hacker
            if role == "hacker":
                state["revealed"]["hacker"]["serial"] = True
                state["revealed"]["hacker"]["feed"] = True
            proj = projector.project(state, role)
            guess = single_role_guess(role, proj, rng)
            if guess["wire_id"] == state["puzzles"]["wires"]["secrets"]["solution"]:
                wire_wins += 1
            if guess["otp"] == state["puzzles"]["otp"]["secrets"]["answer"]:
                otp_wins += 1

        wire_rate = wire_wins / n_seeds
        otp_rate = otp_wins / n_seeds
        assert wire_rate <= (1.0 / wire_count) + 0.10
        assert otp_rate <= 0.01
