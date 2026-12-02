"""Unit tests for determinism, Wires, OTP, terminal commands, and rules engine."""

import copy
import json
import random

import pytest

from apps.game import projector, rules
from apps.game.generator import generate_state
from apps.game.puzzles import registry
from apps.game.puzzles.base import InvalidPayload, NotAllowed, UnknownAction
from apps.game.puzzles.otp import (
    apply_modifier,
    inverse_modifier,
    parse_feed,
    shift_decode,
    shift_encode,
)
from apps.game.puzzles.wires import (
    at_least_two_red,
    digit_sum_gt_15,
    evaluate_rulebook,
    exactly_one_yellow,
    first_is_dotted,
    first_letter_in_first_half_of_alphabet,
    has_black,
    has_vowel,
    last_digit_odd,
    last_is_striped,
    more_than_one_white,
    more_than_two_red,
    no_blue,
)


def test_generation_determinism_independent_of_global_random() -> None:
    """generate_state produces identical JSON for same seed regardless of global random."""
    random.seed(111)
    s1 = generate_state(seed=42, mode="3P", difficulty="normal")
    random.seed(999999)
    s2 = generate_state(seed=42, mode="3P", difficulty="normal")
    s3 = generate_state(seed=43, mode="3P", difficulty="normal")

    assert json.dumps(s1, sort_keys=True) == json.dumps(s2, sort_keys=True)
    assert json.dumps(s1, sort_keys=True) != json.dumps(s3, sort_keys=True)


def test_wires_serial_and_wire_helpers() -> None:
    """Test every pure serial predicate and wire fact helper."""
    assert last_digit_odd("KZ-1023") is True
    assert last_digit_odd("KZ-1024") is False
    assert has_vowel("AE-0000") is True
    assert has_vowel("XZ-0000") is False
    assert digit_sum_gt_15("BC-9900") is True
    assert digit_sum_gt_15("BC-1111") is False
    assert first_letter_in_first_half_of_alphabet("AB-0000") is True
    assert first_letter_in_first_half_of_alphabet("ZZ-0000") is False

    wires = [
        {"id": 1, "colour": "red", "pattern": "dotted", "cut": False},
        {"id": 2, "colour": "red", "pattern": "solid", "cut": False},
        {"id": 3, "colour": "red", "pattern": "solid", "cut": False},
        {"id": 4, "colour": "yellow", "pattern": "solid", "cut": False},
        {"id": 5, "colour": "black", "pattern": "striped", "cut": False},
    ]
    assert more_than_two_red(wires) is True
    assert at_least_two_red(wires) is True
    assert no_blue(wires) is True
    assert exactly_one_yellow(wires) is True
    assert last_is_striped(wires) is True
    assert first_is_dotted(wires) is True
    assert has_black(wires) is True
    assert more_than_one_white(wires) is False


def test_wires_first_match_wins_and_default_rule() -> None:
    """First matching rule wins and default rule guarantees a valid target."""
    wires = [
        {"id": 1, "colour": "blue", "pattern": "solid", "cut": False},
        {"id": 2, "colour": "white", "pattern": "solid", "cut": False},
        {"id": 3, "colour": "red", "pattern": "solid", "cut": False},
    ]
    rulebook = [
        {"if": {"serial": "last_digit_odd", "wire": "no_blue"}, "then": "first"},
        {"if": {"serial": "has_vowel"}, "then": "second"},
        {"if": {}, "then": "last"},
    ]
    # Rule 1 fails (blue present), Rule 2 matches (has vowel) -> id 2
    assert evaluate_rulebook(rulebook, "AB-1231", wires) == 2
    # Rule 2 fails (no vowel) -> default Rule 3 -> id 3
    assert evaluate_rulebook(rulebook, "XZ-1232", wires) == 3


def test_wires_cut_apply_and_errors_never_mutate_input() -> None:
    """Correct/wrong cut effects, already-cut rejection, solved lock, and immutability."""
    state = generate_state(seed=7, mode="3P", difficulty="normal")
    snapshot_before = copy.deepcopy(state)
    solution_id = state["puzzles"]["wires"]["secrets"]["solution"]
    wrong_id = next(
        w["id"]
        for w in state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
        if w["id"] != solution_id
    )

    # Wrong cut adds strike, marks wire cut, returns no hint, leaves right wire uncut
    s1, fb_wrong = rules.apply("agent", "cut_wire", {"wire_id": wrong_id}, state)
    assert state == snapshot_before
    assert fb_wrong == {"result": "wrong"}
    assert s1["strikes"] == 1
    assert s1["puzzles"]["wires"]["status"] == "pending"
    assert s1["progress"]["solved"] == 0
    right_wire = next(
        w for w in s1["puzzles"]["wires"]["hidden"]["agent"]["wires"] if w["id"] == solution_id
    )
    assert right_wire["cut"] is False

    # Cutting already-cut wire is rejected
    with pytest.raises(InvalidPayload):
        rules.apply("agent", "cut_wire", {"wire_id": wrong_id}, s1)

    # Cutting correct wire solves puzzle
    s2, fb_ok = rules.apply("agent", "cut_wire", {"wire_id": solution_id}, s1)
    assert fb_ok == {"result": "disarmed"}
    assert s2["puzzles"]["wires"]["status"] == "solved"
    assert s2["progress"]["solved"] == 1

    # Actions on solved puzzle rejected with NotAllowed
    with pytest.raises(NotAllowed):
        rules.apply("agent", "cut_wire", {"wire_id": solution_id}, s2)

    with pytest.raises(UnknownAction):
        rules.apply("agent", "nonexistent_action", {}, s2)


def test_otp_round_trip_feed_and_validation() -> None:
    """Shift decode + modifiers round-trip, parse_feed works, and entry/validation behave."""
    rng = random.Random(1234)
    for mod in ("none", "reverse", "add1"):
        for mode in ("uniform", "alternating"):
            for k in range(1, 10):
                pattern = {"mode": mode, "shift": k}
                ans = "".join(str(rng.randint(0, 9)) for _ in range(6))
                mid = inverse_modifier(ans, mod)
                cipher = shift_encode(mid, pattern)
                assert apply_modifier(shift_decode(cipher, pattern), mod) == ans

    state = generate_state(seed=15, mode="3P", difficulty="normal")
    otp_p = state["puzzles"]["otp"]
    parsed = parse_feed(otp_p["hidden"]["hacker"]["feed"])
    assert parsed == otp_p["secrets"]["cipher"]

    # Malformed OTPs rejected
    with pytest.raises(InvalidPayload):
        rules.apply("agent", "enter_otp", {"code": "abc"}, state)
    with pytest.raises(InvalidPayload):
        rules.apply("agent", "enter_otp", {"code": "12"}, state)

    # Wrong OTP adds strike and increments attempts
    wrong_code = "000000" if otp_p["secrets"]["answer"] != "000000" else "111111"
    s1, fb_bad = rules.apply("agent", "enter_otp", {"code": wrong_code}, state)
    assert fb_bad == {"result": "rejected"}
    assert s1["strikes"] == 1
    assert s1["puzzles"]["otp"]["attempts"] == 1

    # Correct OTP solves
    s2, fb_good = rules.apply(
        "agent",
        "enter_otp",
        {"code": otp_p["secrets"]["answer"]},
        s1,
    )
    assert fb_good == {"result": "accepted"}
    assert s2["puzzles"]["otp"]["status"] == "solved"
    assert s2["progress"]["solved"] == 1


def test_terminal_reveals_are_idempotent_and_gated() -> None:
    """Hacker projection hides serial/feed until diag/scan; terminal flags are idempotent."""
    state = generate_state(seed=99, mode="3P", difficulty="normal")
    pre = projector.project(state, "hacker")
    assert "serial" not in pre["private"]
    assert "feed" not in pre["private"]
    assert pre["revealed"] == {"serial": False, "feed": False}

    s1, fb_diag = rules.apply("hacker", "terminal_cmd", {"cmd": "diag"}, state)
    assert fb_diag["serial"] == state["puzzles"]["wires"]["hidden"]["hacker"]["serial"]
    s1_again, _ = rules.apply("hacker", "terminal_cmd", {"cmd": "diag"}, s1)
    assert s1_again["revealed"]["hacker"]["serial"] is True

    proj1 = projector.project(s1_again, "hacker")
    assert proj1["private"]["serial"] == fb_diag["serial"]
    assert "feed" not in proj1["private"]

    s2, fb_scan = rules.apply("hacker", "terminal_cmd", {"cmd": "scan"}, s1_again)
    assert fb_scan["header"] == state["puzzles"]["otp"]["hidden"]["hacker"]["header"]
    proj2 = projector.project(s2, "hacker")
    assert proj2["private"]["header"] == fb_scan["header"]
    assert "feed" in proj2["private"]

    _, fb_help = rules.apply("hacker", "terminal_cmd", {"cmd": "help"}, s2)
    assert set(fb_help["commands"]) == {"diag", "scan", "help"}

    with pytest.raises(InvalidPayload):
        rules.apply("hacker", "terminal_cmd", {"cmd": "rm_rf"}, s2)

    assert registry.get("wires") is not None
    assert registry.get("otp") is not None
