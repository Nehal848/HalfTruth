"""Cipher / OTP puzzle module and Hacker terminal commands."""

import copy
import random
import string
from typing import Any

from django.conf import settings

from apps.game.puzzles.base import ActionContext, InvalidPayload, Puzzle
from apps.game.puzzles.registry import register

HEADERS = ("ALF", "BRV", "CHR", "DLT", "ECH", "FXT", "GLF", "HTL", "IND")
LEDS = ("green", "amber", "red")
TERMINAL_COMMANDS = ("diag", "scan", "help", "hint", "clue")
ALL_MODIFIERS = ("none", "reverse", "add1")
EASY_MODIFIERS = ("none", "reverse")


def apply_modifier(digits: str, modifier: str) -> str:
    """Apply the LED modifier transform to decoded OTP digits."""
    if modifier == "none":
        return digits
    if modifier == "reverse":
        return digits[::-1]
    if modifier == "add1":
        return "".join(str((int(ch) + 1) % 10) for ch in digits)
    raise ValueError(f"Unknown modifier: {modifier}")


def inverse_modifier(digits: str, modifier: str) -> str:
    """Undo the LED modifier transform during cipher generation."""
    if modifier == "none":
        return digits
    if modifier == "reverse":
        return digits[::-1]
    if modifier == "add1":
        return "".join(str((int(ch) - 1) % 10) for ch in digits)
    raise ValueError(f"Unknown modifier: {modifier}")


def shift_encode(digits: str, pattern: dict[str, Any]) -> str:
    """Encode intermediate digits using a header shift pattern (mod 10)."""
    mode = pattern["mode"]
    k = int(pattern["shift"])
    out: list[str] = []
    for idx, ch in enumerate(digits):
        delta = k if (mode == "uniform" or idx % 2 == 0) else -k
        out.append(str((int(ch) + delta) % 10))
    return "".join(out)


def shift_decode(cipher: str, pattern: dict[str, Any]) -> str:
    """Decode cipher digits back to intermediate digits using a header shift pattern."""
    mode = pattern["mode"]
    k = int(pattern["shift"])
    out: list[str] = []
    for idx, ch in enumerate(cipher):
        delta = k if (mode == "uniform" or idx % 2 == 0) else -k
        out.append(str((int(ch) - delta) % 10))
    return "".join(out)


def format_feed(header: str, cipher: str, rng: random.Random) -> str:
    """Render cipher digits as ASCII hex bytes inside a noisy hex-looking feed."""
    decoy_bytes = [
        "DE",
        "AD",
        "BE",
        "EF",
        "CA",
        "FE",
        "BA",
        "BE",
        "7F",
        "A4",
        "FF",
        "C3",
        "9E",
        "B2",
        "E1",
        "D0",
    ]
    pad1 = " ".join(rng.choice(decoy_bytes) for _ in range(8))
    pad2 = " ".join(rng.choice(decoy_bytes) for _ in range(8))
    pad3 = " ".join(rng.choice(decoy_bytes) for _ in range(8))
    encoded = " ".join(f"{0x30 + int(ch):02X}" for ch in cipher)
    return "\n".join(
        [
            f"SEG0: {pad1}  [SYNC]",
            f"SEG1: {pad2}  [PKT_HDR]",
            f"SEG2: {encoded}  [DATA:{header}]",
            f"SEG3: {pad3}  [PAD_EOF]",
        ]
    )


def parse_feed(feed: str) -> str:
    """Extract the cipher digit string from the hex feed [DATA:...] line."""
    for line in feed.splitlines():
        if "[DATA:" in line:
            _, rest = line.split(":", 1)
            hex_part = rest.split("[DATA:", 1)[0].strip()
            return "".join(chr(int(tok, 16)) for tok in hex_part.split())
    raise ValueError("Feed does not contain a [DATA:...] segment.")


def _random_answer(rng: random.Random, length: int) -> str:
    while True:
        candidate = "".join(rng.choice(string.digits) for _ in range(length))
        # Avoid palindromes (where reverse == none) and trivial constant strings
        if candidate != candidate[::-1] and len(set(candidate)) > 1:
            return candidate


def _random_header_table(rng: random.Random) -> dict[str, dict[str, Any]]:
    table: dict[str, dict[str, Any]] = {}
    for code in HEADERS:
        mode = rng.choice(("uniform", "alternating"))
        shift = rng.randint(1, 9)
        table[code] = {"mode": mode, "shift": shift}
    return table


def _random_led_table(rng: random.Random, difficulty: str) -> dict[str, str]:
    if difficulty == "easy":
        # Guarantee both 'none' and 'reverse' appear across the 3 LEDs
        choices = ["none", "reverse", rng.choice(EASY_MODIFIERS)]
        rng.shuffle(choices)
        return dict(zip(LEDS, choices, strict=True))
    choices = list(ALL_MODIFIERS)
    rng.shuffle(choices)
    return dict(zip(LEDS, choices, strict=True))


class OtpPuzzle(Puzzle):
    """Multi-role cipher and keypad OTP puzzle."""

    key = "otp"
    roles = ("hacker", "analyst", "agent")
    actions = {
        "enter_otp": ("agent",),
        "enter_auth": ("agent",),
        "terminal_cmd": ("hacker",),
    }

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        otp_length = settings.PUZZLE_DIFFICULTY[difficulty]["otp_length"]
        answer = _random_answer(rng, otp_length)
        header_table = _random_header_table(rng)
        led_table = _random_led_table(rng, difficulty)

        header = rng.choice(HEADERS)
        led = rng.choice(LEDS)
        led_transform = led_table[led]
        pattern = header_table[header]

        intermediate = inverse_modifier(answer, led_transform)
        cipher = shift_encode(intermediate, pattern)
        feed = format_feed(header, cipher, rng)

        out: dict[str, Any] = {
            "public": {"otp_length": otp_length},
            "secrets": {
                "answer": answer,
                "cipher": cipher,
            },
            "hidden": {
                "hacker": {
                    "header": header,
                    "feed": feed,
                },
                "analyst": {
                    "header_table": header_table,
                    "led_table": led_table,
                },
                "agent": {
                    "led": led,
                },
            },
            "status": "pending",
            "attempts": 0,
        }
        if mode == "4P":
            out["auth"] = {"status": "pending"}
        return out

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        base = {
            "status": pstate["status"],
            "otp_length": pstate["public"]["otp_length"],
        }
        if role == "analyst":
            return {
                **base,
                "header_table": copy.deepcopy(pstate["hidden"]["analyst"]["header_table"]),
                "led_table": copy.deepcopy(pstate["hidden"]["analyst"]["led_table"]),
            }
        if role == "agent":
            agent_view: dict[str, Any] = {
                **base,
                "led": pstate["hidden"]["agent"]["led"],
                "attempts": pstate["attempts"],
            }
            if "auth" in pstate:
                agent_view["auth_status"] = pstate["auth"]["status"]
            return agent_view
        # Hacker header/feed are gated by revealed.hacker.feed in projector.py
        return base

    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        _ = ctx
        if not isinstance(payload, dict):
            raise InvalidPayload("Payload must be a JSON object.")
        if action == "enter_otp":
            code = payload.get("code")
            if not isinstance(code, str) or not code or not code.isascii() or not code.isdigit():
                raise InvalidPayload("'code' must be a non-empty string of ASCII digits.")
            return
        if action == "enter_auth":
            code = payload.get("code")
            if (
                not isinstance(code, str)
                or len(code) != 3
                or not code.isascii()
                or not code.isdigit()
            ):
                raise InvalidPayload("'code' must be a 3-digit string.")
            return
        if action == "terminal_cmd":
            cmd = payload.get("cmd")
            if cmd not in TERMINAL_COMMANDS:
                raise InvalidPayload(
                    f"Unknown terminal command '{cmd}'. Allowed: {', '.join(TERMINAL_COMMANDS)}."
                )
            return
        raise InvalidPayload(f"Unsupported action '{action}' for OTP puzzle.")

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

        if action == "terminal_cmd":
            cmd = payload["cmd"]
            if cmd == "help":
                return new_pstate, {"cmd": "help", "commands": list(TERMINAL_COMMANDS)}
            if cmd == "scan":
                return new_pstate, {
                    "cmd": "scan",
                    "header": new_pstate["hidden"]["hacker"]["header"],
                }
            return new_pstate, {"cmd": "diag"}

        code = payload["code"]
        expected_len = new_pstate["public"]["otp_length"]
        if len(code) != expected_len:
            raise InvalidPayload(f"OTP code must be exactly {expected_len} digits.")

        if code == new_pstate["secrets"]["answer"]:
            new_pstate["status"] = "solved"
            return new_pstate, {"result": "accepted"}

        new_pstate["attempts"] += 1
        return new_pstate, {"result": "rejected"}

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        return pstate.get("status") == "solved"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        header = pstate["hidden"]["hacker"]["header"]
        feed = pstate["hidden"]["hacker"]["feed"]
        cipher = parse_feed(feed)
        pattern = pstate["hidden"]["analyst"]["header_table"][header]
        led = pstate["hidden"]["agent"]["led"]
        modifier = pstate["hidden"]["analyst"]["led_table"][led]
        answer = apply_modifier(shift_decode(cipher, pattern), modifier)
        return [
            {
                "role": "hacker",
                "action": "terminal_cmd",
                "payload": {"cmd": "scan"},
            },
            {
                "role": "agent",
                "action": "enter_otp",
                "payload": {"code": answer},
            },
        ]

    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        otp_length = pstate["public"]["otp_length"]
        difficulty = "easy" if otp_length == 4 else ("normal" if otp_length == 6 else "hard")

        if role == "hacker":
            return [
                {
                    "header": rng.choice(HEADERS),
                    "cipher": "".join(rng.choice(string.digits) for _ in range(otp_length)),
                }
                for _ in range(n)
            ]
        if role == "analyst":
            return [
                {
                    "header_table": _random_header_table(rng),
                    "led_table": _random_led_table(rng, difficulty),
                }
                for _ in range(n)
            ]
        if role == "agent":
            return [{"led": LEDS[i % len(LEDS)]} for i in range(n)]
        return []

    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        header = overrides.get("header", pstate["hidden"]["hacker"]["header"])
        if "cipher" in overrides:
            cipher = overrides["cipher"]
        else:
            cipher = parse_feed(pstate["hidden"]["hacker"]["feed"])
        header_table = overrides.get("header_table", pstate["hidden"]["analyst"]["header_table"])
        led_table = overrides.get("led_table", pstate["hidden"]["analyst"]["led_table"])
        led = overrides.get("led", pstate["hidden"]["agent"]["led"])

        answer = apply_modifier(shift_decode(cipher, header_table[header]), led_table[led])
        return frozenset({answer})


otp_puzzle = register(OtpPuzzle())
