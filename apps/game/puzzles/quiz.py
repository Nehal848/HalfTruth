"""Asymmetric Education Quiz puzzle: Analyst sees question, Hacker sees clue, Agent answers."""

import copy
import random
from typing import Any

from apps.game.puzzles import registry
from apps.game.puzzles.base import ActionContext, InvalidPayload, NotAllowed, Puzzle


class QuizPuzzle(Puzzle):
    """Multi-round asymmetric quiz module enabled in Education Mode."""

    key = "quiz"
    roles = ("analyst", "hacker", "agent")
    actions = {"answer_quiz": ("agent",)}

    def is_enabled_for_mode(self, mode: str) -> bool:
        """Quiz is attached conditionally by `generate_initial_state` for Education rooms."""
        return False

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        """Unused for Classic state generation; Education uses `education_bank.build_quiz_pstate`."""
        return {}

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        """Return strictly role-isolated quiz state (question vs clue vs options)."""
        questions = pstate.get("secrets", {}).get("questions", [])
        idx = int(pstate.get("current_round", 0))
        total = int(pstate.get("rounds", len(questions)))
        active_q = questions[idx] if 0 <= idx < len(questions) else None

        out: dict[str, Any] = {
            "status": pstate.get("status", "pending"),
            "topic": pstate.get("topic", ""),
            "rounds": total,
            "current_round": idx,
            "correct_count": int(pstate.get("correct_count", 0)),
            "history": copy.deepcopy(pstate.get("history", [])),
        }

        if role == "analyst":
            out["question"] = active_q["q"] if active_q else None
        elif role == "hacker":
            out["clue"] = active_q["c"] if active_q else None
        elif role == "agent":
            out["options"] = list(active_q["o"]) if active_q else []
        elif role == "judge":
            if active_q:
                out["question"] = active_q["q"]
                out["clue"] = active_q["c"]
                out["options"] = list(active_q["o"])
                out["answer_index"] = active_q["a"]
        return out

    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        """Validate `answer_quiz` choice index (0..3)."""
        if action != "answer_quiz":
            raise InvalidPayload(f"Unsupported action '{action}' for quiz.")
        choice = payload.get("choice")
        if isinstance(choice, bool) or not isinstance(choice, int) or not (0 <= choice <= 3):
            raise InvalidPayload("'choice' must be an integer between 0 and 3.")

    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Evaluate the Agent's answer for the active round."""
        if pstate.get("status") == "solved":
            raise NotAllowed("Quiz module is already solved.")

        new_state = copy.deepcopy(pstate)
        questions = new_state.get("secrets", {}).get("questions", [])
        idx = int(new_state.get("current_round", 0))
        if idx < 0 or idx >= len(questions):
            raise NotAllowed("No active quiz round remaining.")

        q_obj = questions[idx]
        choice = int(payload["choice"])
        is_correct = choice == int(q_obj["a"])
        total = len(questions)

        if is_correct:
            new_state["correct_count"] = int(new_state.get("correct_count", 0)) + 1
            new_state["current_round"] = idx + 1
            new_state.setdefault("history", []).append(
                {
                    "round": idx + 1,
                    "q": q_obj["q"],
                    "chosen": q_obj["o"][choice],
                    "correct": True,
                    "exp": q_obj.get("exp", ""),
                }
            )
            if new_state["current_round"] >= total:
                new_state["status"] = "solved"
            return new_state, {
                "result": "correct",
                "round": idx + 1,
                "total_rounds": total,
                "solved": new_state["status"] == "solved",
                "exp": q_obj.get("exp", ""),
            }

        new_state.setdefault("history", []).append(
            {
                "round": idx + 1,
                "q": q_obj["q"],
                "chosen": q_obj["o"][choice],
                "correct": False,
            }
        )
        return new_state, {
            "result": "wrong",
            "round": idx + 1,
            "total_rounds": total,
            "solved": False,
        }

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        """Return True when all quiz rounds have been answered correctly."""
        return pstate.get("status") == "solved"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        """Return the reference answer sequence for remaining rounds."""
        questions = pstate.get("secrets", {}).get("questions", [])
        start = int(pstate.get("current_round", 0))
        return [
            {"role": "agent", "action": "answer_quiz", "payload": {"choice": int(q["a"])}}
            for q in questions[start:]
        ]

    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        """Quiz does not participate in Classic uniqueness sampling."""
        return []

    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        """Return canonical answer tuple."""
        questions = pstate.get("secrets", {}).get("questions", [])
        return frozenset((i, int(q["a"])) for i, q in enumerate(questions))


registry.register(QuizPuzzle())
