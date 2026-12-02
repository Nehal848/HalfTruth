"""Base classes and exceptions for pluggable puzzle modules."""

import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ActionContext:
    """Deterministic time and session context passed into rules and puzzle methods."""

    now_ms: int
    started_ms: int
    mode: str
    difficulty: str


class RuleError(Exception):
    """Base exception for game rule and puzzle validation failures."""

    code = "rule_error"

    def __init__(
        self,
        message: str = "",
        code: str | None = None,
        feedback: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.feedback = feedback


class UnknownAction(RuleError):
    """Raised when an action name is not registered by any puzzle."""

    code = "unknown_action"


class NotAllowed(RuleError):
    """Raised when a role cannot perform an action or puzzle is already solved."""

    code = "not_allowed"


class InvalidPayload(RuleError):
    """Raised when an action payload fails validation."""

    code = "invalid_payload"


class Puzzle(ABC):
    """Abstract base class for cooperative asymmetric puzzles."""

    key: str = ""
    roles: tuple[str, ...] = ()
    actions: dict[str, tuple[str, ...]] = {}

    def is_enabled_for_mode(self, mode: str) -> bool:
        """Return whether this puzzle participates in the given game mode."""
        return True

    @abstractmethod
    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        """Generate puzzle state: {'public': ..., 'secrets': ..., 'hidden': {role: ...}}."""

    @abstractmethod
    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        """Return the whitelist view of pstate for the given role."""

    @abstractmethod
    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        """Validate action payload; raise InvalidPayload if malformed."""

    @abstractmethod
    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Apply an action to a copy of pstate, returning (new_pstate, feedback)."""

    @abstractmethod
    def is_solved(self, pstate: dict[str, Any]) -> bool:
        """Return True when this puzzle has been solved."""

    @abstractmethod
    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        """Return the reference solution as a list of action dicts."""

    @abstractmethod
    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        """Return n alternative dicts for the hidden variables owned by `role`."""

    @abstractmethod
    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        """Compute canonical hashable solution under the given hidden-variable overrides."""

    def is_strike(self, feedback: dict[str, Any]) -> bool:
        """Return True if the action feedback represents a strike penalty."""
        return feedback.get("result") in ("wrong", "rejected")
