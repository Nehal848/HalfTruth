"""Deterministic seeded world-state generator."""

import hashlib
import random
from typing import TYPE_CHECKING, Any

from django.conf import settings

import apps.game.puzzles  # noqa: F401
from apps.game import environment
from apps.game.education_bank import build_quiz_pstate, get_theme_pack
from apps.game.puzzles import registry
from apps.game.rescue.engine import ChallengeEngine
from apps.game.sequence import build_sequence_state
from apps.game.skins_loader import get_skin_for_topic
from apps.game.validator import validate_state

if TYPE_CHECKING:
    from apps.game.models import GameSession

_FORBIDDEN_AUTH_CODES = frozenset(
    {
        "000",
        "100",
        "200",
        "300",
        "400",
        "500",
        "600",
        "700",
        "800",
        "900",
        "150",
        "250",
        "350",
        "450",
        "550",
        "650",
        "750",
        "850",
        "950",
        "840",
        "720",
        "480",
        "401",
        "403",
        "404",
        "502",
        "503",
    }
)


class GenerationError(Exception):
    """Raised when no valid puzzle state can be generated within max_attempts."""


def _derive_seed(seed: int, label: str) -> int:
    digest = hashlib.sha256(f"{seed}:{label}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def generate_state(seed: int, mode: str = "3P", difficulty: str = "normal") -> dict[str, Any]:
    """Deterministically generate a candidate world state for the given seed, mode, difficulty."""
    if difficulty not in settings.PUZZLE_DIFFICULTY:
        raise ValueError(f"Unsupported difficulty: {difficulty}")

    puzzles_state: dict[str, dict[str, Any]] = {}

    for puzzle in registry.all_for_mode(mode):
        sub_rng = random.Random(_derive_seed(seed, puzzle.key))  # noqa: S311
        puzzles_state[puzzle.key] = puzzle.generate(sub_rng, mode, difficulty)

    state: dict[str, Any] = {
        "meta": {
            "seed": seed,
            "final_seed": seed,
            "attempts": 1,
            "mode": mode,
            "difficulty": difficulty,
        },
        "puzzles": puzzles_state,
        "revealed": {
            "hacker": {
                "serial": False,
                "feed": False,
            }
        },
        "strikes": 0,
        "max_strikes": settings.PUZZLE_DIFFICULTY[difficulty]["max_strikes"],
        "progress": {
            "solved": 0,
            "required": len(puzzles_state),
        },
        "log": [],
    }

    if mode == "4P":
        env_rng = random.Random(f"{seed}:env")  # noqa: S311
        env_config = environment.get_env_config(difficulty)
        state["environment"] = environment.init_environment(env_rng, env_config)

        while True:
            hacker_terminal_comms = env_rng.choice((40, 45, 50, 55))
            otp_vault = env_rng.choice((40, 45, 50, 55))
            if hacker_terminal_comms + otp_vault <= 100:
                break
        auth_reveal_vault = env_rng.choice((60, 65, 70, 75))

        puzzle_digits = (
            puzzles_state.get("wires", {}).get("hidden", {}).get("hacker", {}).get("serial", "")
            + "|"
            + puzzles_state.get("otp", {}).get("secrets", {}).get("cipher", "")
            + "|"
            + puzzles_state.get("otp", {}).get("secrets", {}).get("answer", "")
        )
        while True:
            candidate = f"{env_rng.randint(0, 999):03d}"
            if (
                candidate not in _FORBIDDEN_AUTH_CODES
                and len(set(candidate)) > 1
                and candidate not in puzzle_digits
            ):
                auth_code = candidate
                break

        state["secrets"] = {
            "env_thresholds": {
                "hacker_terminal_comms": hacker_terminal_comms,
                "otp_vault": otp_vault,
                "auth_reveal_vault": auth_reveal_vault,
            },
            "auth_code": auth_code,
        }

    return state


def generate_valid_state(
    seed: int,
    mode: str = "3P",
    difficulty: str = "normal",
    max_attempts: int | None = None,
) -> dict[str, Any]:
    """Generate and validate a world state, incrementing seed until validation passes."""
    limit = settings.PUZZLE_MAX_GENERATION_ATTEMPTS if max_attempts is None else max_attempts
    for attempt in range(limit):
        candidate_seed = seed + attempt
        state = generate_state(candidate_seed, mode, difficulty)
        report = validate_state(state)
        if report.passed:
            state["meta"]["seed"] = seed
            state["meta"]["final_seed"] = candidate_seed
            state["meta"]["attempts"] = attempt + 1
            return state
    raise GenerationError(
        f"Failed to generate a valid {mode}/{difficulty} state within {limit} attempts."
    )


def generate_initial_state(session: "GameSession") -> dict[str, Any]:
    """Entry point called at game start; updates session.seed to final_seed."""
    existing_mission = (session.world_state or {}).get("mission")
    if isinstance(existing_mission, dict) and existing_mission.get("type") == "system_rescue":
        subject = (
            str(existing_mission.get("subject") or existing_mission.get("topic") or "networking")
            .strip()
            .lower()
        )
        try:
            count = int(existing_mission.get("rounds", 5))
        except (TypeError, ValueError):
            count = 5
        if count not in (3, 5, 7):
            count = 5
        rescue_rng = random.Random(  # noqa: S311
            f"{session.seed}:rescue:{subject}:{count}:{session.difficulty}"
        )
        rescue_pstate = ChallengeEngine.build_pstate(
            subject=subject,
            count=count,
            difficulty=session.difficulty,
            rng=rescue_rng,
        )
        base_env_state = (
            generate_valid_state(session.seed, session.mode, session.difficulty)
            if session.mode == "4P"
            else None
        )
        final_seed = base_env_state["meta"]["final_seed"] if base_env_state else session.seed
        session.seed = final_seed
        meta_summary = ChallengeEngine.subject_summary(subject)
        rescue_state: dict[str, Any] = {
            "meta": {
                "seed": session.seed,
                "final_seed": final_seed,
                "attempts": base_env_state["meta"]["attempts"] if base_env_state else 1,
                "mode": session.mode,
                "difficulty": session.difficulty,
                "mission_type": "system_rescue",
            },
            "mission": {
                "type": "system_rescue",
                "subject": subject,
                "rounds": count,
            },
            "puzzles": {
                "rescue": rescue_pstate,
            },
            "rescue_meta": {
                "subject": subject,
                "subject_name": meta_summary["name"],
                "mission_title": meta_summary["mission_title"],
                "hints_left": rescue_pstate["hints_left"],
                "support_left": rescue_pstate["support_left"] if session.mode == "4P" else 0,
                "hint_cost_s": int(
                    getattr(settings, "HT_RESCUE_HINT_COST_S", {}).get(session.difficulty, 10)
                ),
            },
            "strikes": 0,
            "max_strikes": settings.PUZZLE_DIFFICULTY[session.difficulty]["max_strikes"],
            "progress": {
                "solved": 0,
                "required": len(rescue_pstate["secrets"]["challenges"]),
            },
            "log": [],
        }
        if session.mode == "4P" and base_env_state is not None:
            rescue_state["environment"] = base_env_state["environment"]
            rescue_state["secrets"] = base_env_state["secrets"]
        return rescue_state

    if isinstance(existing_mission, dict) and existing_mission.get("type") == "education":
        topic = str(existing_mission.get("topic") or "Networking")
        theme_pack = get_theme_pack(topic)
        skin = get_skin_for_topic(topic)
        base_state = generate_valid_state(session.seed, session.mode, session.difficulty)
        quiz_state = build_quiz_pstate(
            existing_mission,
            session.seed,
            difficulty=session.difficulty,
        )
        rounds = int(quiz_state["rounds"])
        relaxed = bool(quiz_state.get("relaxed", False))
        preview = (session.initial_state or {}).get("quiz_preview")
        if isinstance(preview, list) and len(preview) >= rounds:
            from apps.game.education_bank import _to_internal_question
            from apps.game.education_rounds import upgrade_split_question_card

            quiz_state["secrets"]["questions"] = [
                upgrade_split_question_card(_to_internal_question(q), topic)
                for q in preview[:rounds]
            ]
            for idx, card in enumerate(quiz_state["secrets"]["questions"]):
                card["is_final_gate"] = idx == rounds - 1

        cards = quiz_state["secrets"]["questions"]
        seq_state = build_sequence_state(
            rounds,
            difficulty=session.difficulty,
            cards=cards,
            relaxed=relaxed,
        )
        hint_cost_s = 0 if relaxed else int(settings.HT_HINT_COST_S.get(session.difficulty, 10))
        state: dict[str, Any] = {
            "meta": {
                "seed": session.seed,
                "final_seed": base_state["meta"]["final_seed"],
                "attempts": base_state["meta"]["attempts"],
                "mode": session.mode,
                "difficulty": session.difficulty,
            },
            "mission": existing_mission,
            "theme_pack": theme_pack,
            "skin": skin,
            "puzzles": {
                "wires": base_state["puzzles"]["wires"],
                "otp": base_state["puzzles"]["otp"],
                "quiz": quiz_state,
            },
            "sequence": seq_state,
            "education_meta": {
                "hints_left": int(settings.HT_HINTS.get(session.difficulty, 2)),
                "review_tokens_left": (
                    int(settings.HT_REVIEW_TOKENS.get(session.difficulty, 2))
                    if session.mode == "4P"
                    else 0
                ),
                "time_bank_left": (
                    int(settings.HT_HINTS.get(session.difficulty, 2)) if session.mode == "4P" else 0
                ),
                "hint_cost_s": hint_cost_s,
                "pass_mark": float(settings.HT_PASS_MARK),
                "relaxed": relaxed,
            },
            "revealed": {"hacker": {"serial": False, "feed": False}},
            "strikes": 0,
            "max_strikes": settings.PUZZLE_DIFFICULTY[session.difficulty]["max_strikes"],
            "progress": {"solved": 0, "required": len(seq_state["schedule"])},
            "log": [],
        }
        if session.mode == "4P":
            state["environment"] = base_state["environment"]
            state["secrets"] = base_state["secrets"]
        return state

    state = generate_valid_state(session.seed, session.mode, session.difficulty)
    if isinstance(existing_mission, dict):
        state["mission"] = existing_mission
    session.seed = state["meta"]["final_seed"]
    return state
