"""Validator, 200/1000-seed, team bot, single-role chance, and no-leak tests."""

import copy
import json
import random

import pytest

from apps.game import projector
from apps.game.bot import play_state_with_bot, single_role_guess
from apps.game.generator import generate_valid_state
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
