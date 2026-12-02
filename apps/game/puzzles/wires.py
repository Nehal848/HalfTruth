"""Wires puzzle module (Agent holds wires, Hacker holds serial, Analyst holds rulebook)."""

import copy
import random
import string
from typing import Any

from django.conf import settings

from apps.game.puzzles.base import ActionContext, InvalidPayload, Puzzle
from apps.game.puzzles.registry import register

WIRE_COLOURS = ("red", "blue", "yellow", "black", "white")
WIRE_PATTERNS = ("solid", "striped", "dotted")
POSITIONAL_TARGETS = ("first", "second", "last", "second_to_last")


# --- Pure serial property helpers ---


def last_digit_odd(serial: str) -> bool:
    """Return True if the final digit of serial AA-NNNN is odd."""
    return int(serial[-1]) % 2 == 1


def has_vowel(serial: str) -> bool:
    """Return True if either prefix letter of serial AA-NNNN is a vowel."""
    return any(ch in "AEIOU" for ch in serial[:2])


def digit_sum_gt_15(serial: str) -> bool:
    """Return True if the sum of the 4 digits in serial AA-NNNN exceeds 15."""
    digits = serial.split("-")[1]
    return sum(int(ch) for ch in digits) > 15


def first_letter_in_first_half_of_alphabet(serial: str) -> bool:
    """Return True if the first letter of serial AA-NNNN is between A and M."""
    return "A" <= serial[0] <= "M"


SERIAL_PROPERTIES: dict[str, tuple[Any, str]] = {
    "last_digit_odd": (last_digit_odd, "the serial's last digit is odd"),
    "has_vowel": (has_vowel, "the serial contains a vowel"),
    "digit_sum_gt_15": (digit_sum_gt_15, "the sum of the serial's digits is greater than fifteen"),
    "first_letter_in_first_half_of_alphabet": (
        first_letter_in_first_half_of_alphabet,
        "the serial's first letter is in the first half of the alphabet",
    ),
}


# --- Pure wire fact helpers ---


def more_than_two_red(wires: list[dict[str, Any]]) -> bool:
    return sum(1 for w in wires if w["colour"] == "red") > 2


def at_least_two_red(wires: list[dict[str, Any]]) -> bool:
    return sum(1 for w in wires if w["colour"] == "red") >= 2


def no_blue(wires: list[dict[str, Any]]) -> bool:
    return all(w["colour"] != "blue" for w in wires)


def exactly_one_yellow(wires: list[dict[str, Any]]) -> bool:
    return sum(1 for w in wires if w["colour"] == "yellow") == 1


def last_is_striped(wires: list[dict[str, Any]]) -> bool:
    return wires[-1]["pattern"] == "striped"


def first_is_dotted(wires: list[dict[str, Any]]) -> bool:
    return wires[0]["pattern"] == "dotted"


def has_black(wires: list[dict[str, Any]]) -> bool:
    return any(w["colour"] == "black" for w in wires)


def more_than_one_white(wires: list[dict[str, Any]]) -> bool:
    return sum(1 for w in wires if w["colour"] == "white") > 1


WIRE_FACTS: dict[str, tuple[Any, str]] = {
    "more_than_two_red": (more_than_two_red, "there are more than two red wires"),
    "at_least_two_red": (at_least_two_red, "there are at least two red wires"),
    "no_blue": (no_blue, "there are no blue wires"),
    "exactly_one_yellow": (exactly_one_yellow, "there is exactly one yellow wire"),
    "last_is_striped": (last_is_striped, "the last wire is striped"),
    "first_is_dotted": (first_is_dotted, "the first wire is dotted"),
    "has_black": (has_black, "there is at least one black wire"),
    "more_than_one_white": (more_than_one_white, "there is more than one white wire"),
}


TARGET_TEXT: dict[str, str] = {
    "first": "the first wire",
    "second": "the second wire",
    "last": "the last wire",
    "second_to_last": "the second-to-last wire",
    **{f"first_{c}": f"the first {c} wire" for c in WIRE_COLOURS},
    **{f"last_{c}": f"the last {c} wire" for c in WIRE_COLOURS},
}
ALL_TARGETS: tuple[str, ...] = tuple(TARGET_TEXT.keys())


def resolve_target(wires: list[dict[str, Any]], target: str) -> int | None:
    """Resolve a symbolic target (e.g. 'first', 'last_red') to a 1-based wire id."""
    if not wires:
        return None
    if target == "first":
        return int(wires[0]["id"])
    if target == "second":
        return int(wires[1]["id"]) if len(wires) >= 2 else None
    if target == "last":
        return int(wires[-1]["id"])
    if target == "second_to_last":
        return int(wires[-2]["id"]) if len(wires) >= 2 else None
    if target.startswith("first_"):
        colour = target.removeprefix("first_")
        for w in wires:
            if w["colour"] == colour:
                return int(w["id"])
        return None
    if target.startswith("last_"):
        colour = target.removeprefix("last_")
        for w in reversed(wires):
            if w["colour"] == colour:
                return int(w["id"])
        return None
    return None


def evaluate_rulebook(
    rules: list[dict[str, Any]],
    serial: str,
    wires: list[dict[str, Any]],
) -> int:
    """Evaluate ordered rules (first match wins); default rule guarantees an integer wire_id."""
    for rule in rules:
        cond = rule.get("if", {})
        serial_key = cond.get("serial")
        wire_key = cond.get("wire")
        if serial_key is not None and not SERIAL_PROPERTIES[serial_key][0](serial):
            continue
        if wire_key is not None and not WIRE_FACTS[wire_key][0](wires):
            continue
        target_id = resolve_target(wires, rule["then"])
        if target_id is not None:
            return target_id
    return int(wires[-1]["id"])


def format_rulebook(rules: list[dict[str, Any]]) -> list[str]:
    """Render structured rules into deterministic human-readable lines without digits."""
    lines: list[str] = []
    for rule in rules:
        cond = rule.get("if", {})
        target_phrase = TARGET_TEXT[rule["then"]]
        clauses: list[str] = []
        if "serial" in cond:
            clauses.append(SERIAL_PROPERTIES[cond["serial"]][1])
        if "wire" in cond:
            clauses.append(WIRE_FACTS[cond["wire"]][1])
        if not clauses:
            lines.append(f"Otherwise, cut {target_phrase}.")
        else:
            joined = " and ".join(clauses)
            lines.append(f"If {joined}, cut {target_phrase}.")
    return lines


def _random_serial(rng: random.Random) -> str:
    letters = "".join(rng.choice(string.ascii_uppercase) for _ in range(2))
    digits = "".join(rng.choice(string.digits) for _ in range(4))
    return f"{letters}-{digits}"


def _random_wires(rng: random.Random, count: int) -> list[dict[str, Any]]:
    wires = [
        {
            "id": i,
            "colour": rng.choice(WIRE_COLOURS),
            "pattern": rng.choice(WIRE_PATTERNS),
            "cut": False,
        }
        for i in range(1, count + 1)
    ]
    if len({w["colour"] for w in wires}) < 2:
        other_colours = [c for c in WIRE_COLOURS if c != wires[0]["colour"]]
        wires[-1]["colour"] = rng.choice(other_colours)
    if len({w["pattern"] for w in wires}) < 2:
        other_patterns = [p for p in WIRE_PATTERNS if p != wires[0]["pattern"]]
        wires[-1]["pattern"] = rng.choice(other_patterns)
    return wires


def _available_targets(wires: list[dict[str, Any]]) -> list[str]:
    present_colours = sorted({w["colour"] for w in wires})
    targets = list(POSITIONAL_TARGETS)
    for colour in present_colours:
        targets.append(f"first_{colour}")
        targets.append(f"last_{colour}")
    return targets


def _random_rules(
    rng: random.Random,
    rule_count: int,
    wires: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    serial_keys = tuple(SERIAL_PROPERTIES.keys())
    wire_keys = tuple(WIRE_FACTS.keys())
    targets = _available_targets(wires)

    rules: list[dict[str, Any]] = []
    # Guarantee at least one rule matches the wire layout and depends on a serial property
    # with a target distinct from the default rule so all roles remain necessary.
    matching_wire_facts = [k for k, (fn, _) in WIRE_FACTS.items() if fn(wires)]
    if not matching_wire_facts:
        matching_wire_facts = list(wire_keys)

    default_target = rng.choice(POSITIONAL_TARGETS)
    default_id = resolve_target(wires, default_target)
    distinct_targets = [t for t in targets if resolve_target(wires, t) != default_id]
    if not distinct_targets:
        distinct_targets = [t for t in POSITIONAL_TARGETS if t != default_target]

    active_serial_prop = rng.choice(serial_keys)
    active_wire_fact = rng.choice(matching_wire_facts)
    active_target = rng.choice(distinct_targets)

    # Pick an index in the conditional rules for the guaranteed joint rule
    pivot_idx = rng.randrange(rule_count)
    for idx in range(rule_count):
        if idx == pivot_idx:
            rules.append(
                {
                    "if": {"serial": active_serial_prop, "wire": active_wire_fact},
                    "then": active_target,
                }
            )
        else:
            rules.append(
                {
                    "if": {
                        "serial": rng.choice(serial_keys),
                        "wire": rng.choice(wire_keys),
                    },
                    "then": rng.choice(targets),
                }
            )

    rules.append({"if": {}, "then": default_target})
    return rules


class WiresPuzzle(Puzzle):
    """Multi-role wire cutting puzzle."""

    key = "wires"
    roles = ("hacker", "analyst", "agent")
    actions = {"cut_wire": ("agent",)}

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        diff_cfg = settings.PUZZLE_DIFFICULTY[difficulty]
        wire_count = diff_cfg["wire_count"]
        rule_count = diff_cfg["rule_count"]

        serial = _random_serial(rng)
        wires = _random_wires(rng, wire_count)
        rules = _random_rules(rng, rule_count, wires)
        solution = evaluate_rulebook(rules, serial, wires)
        rulebook_lines = format_rulebook(rules)

        return {
            "public": {"wire_count": wire_count},
            "secrets": {
                "solution": solution,
                "rules": rules,
            },
            "hidden": {
                "hacker": {"serial": serial},
                "analyst": {"rulebook": rulebook_lines},
                "agent": {"wires": wires},
            },
            "status": "pending",
            "attempts": 0,
        }

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        base = {"status": pstate["status"]}
        if role == "agent":
            return {
                **base,
                "wires": copy.deepcopy(pstate["hidden"]["agent"]["wires"]),
            }
        if role == "analyst":
            return {
                **base,
                "rulebook": list(pstate["hidden"]["analyst"]["rulebook"]),
            }
        # Hacker serial is gated by revealed.hacker.serial in projector.py
        return base

    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        _ = ctx
        if action != "cut_wire":
            raise InvalidPayload(f"Unsupported action '{action}' for wires puzzle.")
        if not isinstance(payload, dict) or "wire_id" not in payload:
            raise InvalidPayload("Payload must include integer 'wire_id'.")
        wire_id = payload["wire_id"]
        if isinstance(wire_id, bool) or not isinstance(wire_id, int):
            raise InvalidPayload("'wire_id' must be an integer.")

    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.validate_payload(action, payload, ctx=ctx)
        new_pstate = copy.deepcopy(pstate)
        wire_id = payload["wire_id"]
        wires = new_pstate["hidden"]["agent"]["wires"]

        target_wire = next((w for w in wires if w["id"] == wire_id), None)
        if target_wire is None:
            raise InvalidPayload(f"Wire {wire_id} does not exist.")
        if target_wire["cut"]:
            raise InvalidPayload(f"Wire {wire_id} has already been cut.")

        target_wire["cut"] = True
        if wire_id == new_pstate["secrets"]["solution"]:
            new_pstate["status"] = "solved"
            return new_pstate, {"result": "disarmed"}

        new_pstate["attempts"] += 1
        return new_pstate, {"result": "wrong"}

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        return pstate.get("status") == "solved"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        serial = pstate["hidden"]["hacker"]["serial"]
        wires = pstate["hidden"]["agent"]["wires"]
        rules = pstate["secrets"]["rules"]
        wire_id = evaluate_rulebook(rules, serial, wires)
        return [
            {
                "role": "agent",
                "action": "cut_wire",
                "payload": {"wire_id": wire_id},
            }
        ]

    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        wires = pstate["hidden"]["agent"]["wires"]
        wire_count = len(wires)
        rule_count = max(1, len(pstate["secrets"]["rules"]) - 1)
        if role == "hacker":
            return [{"serial": _random_serial(rng)} for _ in range(n)]
        if role == "agent":
            return [{"wires": _random_wires(rng, wire_count)} for _ in range(n)]
        if role == "analyst":
            return [{"rules": _random_rules(rng, rule_count, wires)} for _ in range(n)]
        return []

    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        serial = overrides.get("serial", pstate["hidden"]["hacker"]["serial"])
        wires = overrides.get("wires", pstate["hidden"]["agent"]["wires"])
        rules = overrides.get("rules", pstate["secrets"]["rules"])
        return frozenset({evaluate_rulebook(rules, serial, wires)})


wires_puzzle = register(WiresPuzzle())
