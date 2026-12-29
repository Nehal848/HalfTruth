"""Deterministic unit tests for simulate_game and balance_report management commands."""

from io import StringIO

from django.core.management import call_command

from apps.game.management.commands.balance_report import (
    evaluate_difficulty_strategy,
    evaluate_states_for_strategy,
    run_balance_suite,
)


def test_simulate_game_command_3p_and_4p_modes() -> None:
    out_3p = StringIO()
    call_command(
        "simulate_game", "--seed", "42", "--mode", "3P", "--difficulty", "easy", stdout=out_3p
    )
    txt_3p = out_3p.getvalue()
    assert "Generated state: seed=42" in txt_3p
    assert "Validator passed=True" in txt_3p
    assert "--- Projection: hacker ---" in txt_3p
    assert "--- Projection: coordinator ---" not in txt_3p

    out_3p_sol = StringIO()
    call_command(
        "simulate_game",
        "--seed",
        "42",
        "--mode",
        "3P",
        "--difficulty",
        "easy",
        "--show-solution",
        stdout=out_3p_sol,
    )
    assert "--- Team Bot Solution Sequence ---" in out_3p_sol.getvalue()
    assert "Final outcome:" in out_3p_sol.getvalue()

    out_4p = StringIO()
    call_command(
        "simulate_game",
        "--seed",
        "42",
        "--mode",
        "4P",
        "--difficulty",
        "easy",
        "--show-solution",
        stdout=out_4p,
    )
    txt_4p = out_4p.getvalue()
    assert "--- Projection: coordinator ---" in txt_4p
    assert "--- 4P Bot Timeline (strategy=competent) ---" in txt_4p

    out_4p_idle = StringIO()
    call_command(
        "simulate_game",
        "--seed",
        "42",
        "--mode",
        "4P",
        "--difficulty",
        "easy",
        "--idle-coordinator",
        stdout=out_4p_idle,
    )
    assert "--- 4P Bot Timeline (strategy=idle) ---" in out_4p_idle.getvalue()


def test_balance_report_helpers_and_command() -> None:
    empty = evaluate_states_for_strategy([], difficulty="easy", strategy="competent")
    assert empty["n"] == 0
    assert empty["win_rate"] == 0.0

    row = evaluate_difficulty_strategy("easy", "competent", num_seeds=1, base_seed=100)
    assert row["difficulty"] == "easy"
    assert row["strategy"] == "competent"
    assert row["n"] == 1
    assert "reasons" in row

    rows = run_balance_suite(num_seeds=1, base_seed=100)
    assert len(rows) == 9  # 3 difficulties x 3 strategies

    out = StringIO()
    call_command("balance_report", "--seeds", "1", "--base-seed", "100", stdout=out)
    txt = out.getvalue()
    assert "4P Environment Balance Report (seeds=1, base=100)" in txt
    assert "competent" in txt
    assert "idle" in txt
    assert "sloppy" in txt
