"""Puzzle plugin wrapping the Shared Challenge Engine for Mission: System Rescue."""

import random
from typing import Any

from apps.game.puzzles import registry
from apps.game.puzzles.base import ActionContext, InvalidPayload, Puzzle
from apps.game.rescue.engine import ChallengeEngine
from apps.game.rescue.projector import ChallengeProjector


class RescuePuzzle(Puzzle):
    """Unified plugin dispatching System Rescue interactive challenges."""

    key = "rescue"
    roles = ("hacker", "analyst", "agent", "coordinator")
    actions = {
        "rescue_start": ("hacker", "analyst", "agent", "coordinator"),
        "rescue_inspect": ("hacker",),
        "rescue_connect": ("agent",),
        "rescue_submit": ("agent",),
        "rescue_hint": ("hacker", "analyst", "agent"),
        "rescue_support": ("coordinator",),
    }

    def is_enabled_for_mode(self, mode: str) -> bool:
        return False

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        return ChallengeEngine.build_pstate(
            subject="networking",
            count=5,
            difficulty=difficulty,
            rng=rng,
        )

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        return ChallengeProjector.project(pstate, role)

    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        if not isinstance(payload, dict):
            raise InvalidPayload("Payload must be a JSON object.")
        if action == "rescue_inspect":
            cmd = payload.get("command")
            if not isinstance(cmd, str) or not cmd.strip() or len(cmd) > 40:
                raise InvalidPayload("rescue_inspect requires a non-empty 'command' string.")
        elif action == "rescue_support":
            kind = payload.get("kind", "stabilize")
            if kind not in ("stabilize", "isolate", "restart"):
                raise InvalidPayload("Support kind must be 'stabilize', 'isolate', or 'restart'.")

    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        difficulty = ctx.difficulty if ctx is not None else "normal"
        return ChallengeEngine.handle_action(
            pstate,
            role=role,
            action=action,
            payload=payload,
            difficulty=difficulty,
        )

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        return pstate.get("status") == "solved"

    def is_strike(self, feedback: dict[str, Any]) -> bool:
        return feedback.get("result") == "strike"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        return []

    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        return []

    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        return frozenset()


registry.register(RescuePuzzle())
