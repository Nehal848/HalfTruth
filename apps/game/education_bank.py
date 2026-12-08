"""Curated preset question banks, theme packs, and Education Mode quiz builder."""

from __future__ import annotations

import json
import random
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from apps.game.education_rounds import (
    build_expedition_rounds,
    get_atlas_meta,
    upgrade_split_question_card,
)

BANKS_DIR = Path(settings.BASE_DIR) / "content" / "banks"
PRESET_TOPIC_IDS = ("networking", "cybersecurity", "python", "biology", "history")

CLASSIC_THEME_PACK: dict[str, Any] = {
    "id": "classic",
    "topic": "Classic",
    "banner": "HALFTRUTH NODE TERMINAL",
    "serial_label": "SERIAL NUMBER",
    "wire_names": {
        "red": "red",
        "blue": "blue",
        "yellow": "yellow",
        "black": "black",
        "white": "white",
    },
    "feed_lines": [
        "ENCRYPTED TELEMETRY STREAM ACTIVE",
        "SIGNAL AUTHENTICATION PENDING",
        "NODE DIAGNOSTIC CHANNEL OPEN",
    ],
    "rule_verbs": ["cut"],
    "glossary": [],
    "concept_tags": [],
    "source": "curated",
    "reviewed": True,
}

TIER_WEIGHTS: dict[str, tuple[float, float, float]] = {
    "easy": (0.60, 0.40, 0.00),
    "normal": (0.20, 0.60, 0.20),
    "hard": (0.00, 0.40, 0.60),
}

_URL_RE = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
_MARKUP_RE = re.compile(r"<[a-zA-Z][^>]*>")


def _clean_text(val: Any) -> str:
    text = unicodedata.normalize("NFKC", str(val or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf")).strip()


def validate_question(item: dict[str, Any]) -> tuple[bool, str]:
    """Validate a single question against Master Prompt v2 section 6.7 anti-leak & schema rules."""
    q_type = str(item.get("type", "mcq"))
    stem = str(item.get("stem") or item.get("q") or "")
    clue = str(item.get("clue") or item.get("c") or "")
    options = list(item.get("options") or item.get("o") or [])
    explanation = str(item.get("explanation") or item.get("exp") or "")
    try:
        correct_idx = int(
            item["correct_index"] if "correct_index" in item else item.get("a", -1)
        )
    except (TypeError, ValueError):
        return False, "invalid_correct_index"

    if q_type not in ("mcq", "truefalse"):
        return False, "invalid_type"
    if not (10 <= len(stem) <= 200) or stem != stem.strip():
        return False, "invalid_stem_length"
    if not (3 <= len(clue) <= 120) or clue != clue.strip():
        return False, "invalid_clue_length"
    if not (10 <= len(explanation) <= 300):
        return False, "invalid_explanation_length"

    for field_val in (stem, clue, explanation, *options):
        if _URL_RE.search(field_val) or _MARKUP_RE.search(field_val):
            return False, "disallowed_markup_or_url"
        if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in field_val):
            return False, "control_chars"

    if q_type == "truefalse":
        if [str(o) for o in options] != ["True", "False"]:
            return False, "invalid_truefalse_options"
    else:
        if len(options) != 4:
            return False, "invalid_mcq_option_count"
        for opt in options:
            if not (1 <= len(str(opt)) <= 60) or str(opt) != str(opt).strip():
                return False, "invalid_option_length"

    norm_opts = [re.sub(r"\s+", " ", str(o).strip().lower()) for o in options]
    if len(set(norm_opts)) != len(norm_opts):
        return False, "duplicate_options"

    for i, a_opt in enumerate(norm_opts):
        if len(a_opt) <= 3:
            continue
        for j, b_opt in enumerate(norm_opts):
            if i != j and len(b_opt) > 3 and a_opt in b_opt:
                return False, "substring_option_overlap"

    if not (0 <= correct_idx < len(options)):
        return False, "correct_index_out_of_range"

    answer_text = str(options[correct_idx]).strip()
    if len(answer_text) >= 2:
        ans_pat = re.compile(rf"(?<!\w){re.escape(answer_text)}(?!\w)", re.IGNORECASE)
        if ans_pat.search(clue):
            return False, "clue_leaks_answer"
    if len(answer_text) >= 4:
        ans_pat = re.compile(rf"(?<!\w){re.escape(answer_text)}(?!\w)", re.IGNORECASE)
        if ans_pat.search(stem):
            return False, "stem_leaks_answer"

    return True, ""


def validate_theme_pack(pack: Any) -> bool:
    """Validate theme pack fields per section 6.2."""
    if not isinstance(pack, dict):
        return False
    required_str = ("id", "topic", "banner", "serial_label")
    if any(not isinstance(pack.get(k), str) or not pack[k].strip() for k in required_str):
        return False
    wires = pack.get("wire_names")
    if not isinstance(wires, dict):
        return False
    for color in ("red", "blue", "yellow", "black", "white"):
        val = wires.get(color)
        if not isinstance(val, str) or not (3 <= len(val) <= 16):
            return False
    if len(set(v.lower() for v in wires.values())) != 5:
        return False
    if not isinstance(pack.get("feed_lines"), list) or not (3 <= len(pack["feed_lines"]) <= 6):
        return False
    if not isinstance(pack.get("rule_verbs"), list) or not (1 <= len(pack["rule_verbs"]) <= 4):
        return False
    return True


def _to_internal_question(item: dict[str, Any]) -> dict[str, Any]:
    """Normalize a bank question into the compact internal/shuffled format."""
    return {
        "id": str(item.get("id", "")),
        "topic": str(item.get("topic", "")),
        "type": str(item.get("type", "mcq")),
        "q": str(item.get("stem") or item.get("q") or ""),
        "c": str(item.get("clue") or item.get("c") or ""),
        "o": list(item.get("options") or item.get("o") or []),
        "a": int(item["correct_index"] if "correct_index" in item else item["a"]),
        "exp": str(item.get("explanation") or item.get("exp") or ""),
        "difficulty": int(item.get("difficulty", 2)),
        "tags": list(item.get("tags") or []),
        "source": str(item.get("source", "curated")),
        "reviewed": bool(item.get("reviewed", True)),
        "bank_version": str(item.get("bank_version", "2026-12")),
    }


@lru_cache(maxsize=8)
def load_bank(topic_id: str) -> dict[str, Any]:
    """Load and return a curated topic bank JSON by normalized topic_id."""
    norm = str(topic_id or "").strip().lower()
    path = BANKS_DIR / f"{norm}.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _build_preset_banks() -> dict[str, list[dict[str, Any]]]:
    banks: dict[str, list[dict[str, Any]]] = {}
    for tid in PRESET_TOPIC_IDS:
        raw = load_bank(tid)
        if not raw:
            continue
        label = str(raw.get("theme_pack", {}).get("topic") or tid.title())
        banks[label] = [_to_internal_question(q) for q in raw.get("questions", [])]
    return banks


PRESET_BANKS: dict[str, list[dict[str, Any]]] = _build_preset_banks()


def get_theme_pack(topic: str) -> dict[str, Any]:
    """Return the validated theme pack for a preset topic, or Classic fallback."""
    norm = _clean_text(topic).lower()
    if norm in PRESET_TOPIC_IDS:
        bank = load_bank(norm)
        pack = bank.get("theme_pack")
        if isinstance(pack, dict) and validate_theme_pack(pack):
            return dict(pack)
    return dict(CLASSIC_THEME_PACK)


def select_tier_counts(rounds: int, difficulty: str) -> tuple[int, int, int]:
    """Allocate `rounds` across Tiers 1, 2, 3 using largest-remainder rounding."""
    weights = TIER_WEIGHTS.get(difficulty, TIER_WEIGHTS["normal"])
    exact = [w * rounds for w in weights]
    floors = [int(x) for x in exact]
    remainder = rounds - sum(floors)
    order = sorted(range(3), key=lambda i: exact[i] - floors[i], reverse=True)
    for idx in order[:remainder]:
        floors[idx] += 1
    return floors[0], floors[1], floors[2]


def _shuffle_question_options(q: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    """Shuffle MCQ options deterministically with `rng` and recompute `a`."""
    item = dict(q)
    opts = list(item["o"])
    if item.get("type") == "truefalse" or len(opts) <= 2:
        return item
    ans_idx = int(item["a"])
    indexed = list(enumerate(opts))
    rng.shuffle(indexed)
    item["o"] = [text for _, text in indexed]
    item["a"] = next(i for i, (orig_i, _) in enumerate(indexed) if orig_i == ans_idx)
    return item


def _fallback_custom_questions(topic: str, rounds: int, rng: random.Random) -> list[dict[str, Any]]:
    """Deterministic fallback questions when AI is disabled/offline."""
    templates = [
        (
            f"Which principle is most central when analyzing {topic}?",
            "Focus on the underlying mechanism rather than surface labels.",
            [
                "Cause-and-effect structure",
                "Unrelated visual styling",
                "Random trial and error",
                "Ignoring system constraints",
            ],
            0,
            f"Understanding cause-and-effect relationships is essential in {topic}.",
        ),
        (
            f"What is the best first step before modifying a live {topic} system?",
            "Verify current state before making irreversible changes.",
            [
                "Inspect baseline telemetry",
                "Guess and cut immediately",
                "Disable all logging",
                "Skip verification",
            ],
            0,
            f"Inspecting baseline telemetry prevents blind mistakes in {topic}.",
        ),
        (
            f"Why do teams split {topic} tasks across independent viewpoints?",
            "Cross-checking reduces single-point mistakes.",
            [
                "Independent verification",
                "Hiding requirements",
                "Duplicating identical work",
                "Skipping communication",
            ],
            0,
            "Asymmetric collaboration forces explicit verification before acting.",
        ),
        (
            f"What happens if assumptions about {topic} go untested under time pressure?",
            "Unverified assumptions lead to avoidable errors.",
            [
                "Avoidable cascading errors",
                "Guaranteed instant success",
                "Automatic self-healing",
                "Zero risk of failure",
            ],
            0,
            f"Testing assumptions early prevents cascading errors in {topic}.",
        ),
        (
            f"Which habit improves accuracy during {topic} problem solving?",
            "Confirming rules against live observations.",
            [
                "Cross-checking rules and data",
                "Relying on memory alone",
                "Acting without reading",
                "Ignoring error feedback",
            ],
            0,
            "Combining rules with live observations yields reliable solutions.",
        ),
        (
            f"How should conflicting evidence in {topic} be resolved?",
            "Check the authoritative source of truth.",
            [
                "Verify authoritative source",
                "Pick the fastest guess",
                "Ignore the contradiction",
                "Restart without checking",
            ],
            0,
            "Resolving contradictions against authoritative data prevents wrong moves.",
        ),
        (
            f"What makes a {topic} solution reproducible?",
            "Using the same inputs and documented rules.",
            [
                "Same inputs and explicit rules",
                "Undocumented guesswork",
                "Changing rules mid-run",
                "Skipping validation",
            ],
            0,
            "Reproducibility depends on explicit rules and recorded initial inputs.",
        ),
    ]
    out: list[dict[str, Any]] = []
    for idx, (q, c, opts, ans_idx, exp) in enumerate(templates[:rounds], start=1):
        item = {
            "id": f"custom-{idx:03d}",
            "topic": topic,
            "type": "mcq",
            "q": q,
            "c": c,
            "o": list(opts),
            "a": ans_idx,
            "exp": exp,
            "difficulty": min(3, 1 + (idx - 1) // 2),
            "tags": [topic],
            "source": "generated",
            "reviewed": False,
            "bank_version": "2026-12",
        }
        out.append(_shuffle_question_options(item, rng))
    return out


def generate_questions(
    topic: str,
    rounds: int,
    seed: int,
    difficulty: str = "normal",
) -> list[dict[str, Any]]:
    """Return `rounds` tier-ordered questions for `topic` using `seed` and `difficulty`."""
    clean_rounds = rounds if rounds in (3, 5, 7) else 5
    rng = random.Random(seed)  # noqa: S311
    norm_topic = _clean_text(topic)
    matched_key = next(
        (k for k in PRESET_BANKS if k.lower() == norm_topic.lower()),
        None,
    )
    if matched_key is not None:
        pool = list(PRESET_BANKS[matched_key])
        by_tier: dict[int, list[dict[str, Any]]] = {1: [], 2: [], 3: []}
        for q in pool:
            by_tier.setdefault(int(q.get("difficulty", 2)), []).append(q)
        for tier_list in by_tier.values():
            rng.shuffle(tier_list)

        t1, t2, t3 = select_tier_counts(clean_rounds, difficulty)
        selected: list[dict[str, Any]] = []
        for tier, count in ((1, t1), (2, t2), (3, t3)):
            selected.extend(by_tier[tier][:count])

        # Fallback top-up if a partial pool ever had fewer than needed
        if len(selected) < clean_rounds:
            used_ids = {q["id"] for q in selected}
            remaining = [q for q in pool if q["id"] not in used_ids]
            rng.shuffle(remaining)
            selected.extend(remaining[: clean_rounds - len(selected)])

        selected.sort(key=lambda q: int(q.get("difficulty", 2)))
        return [_shuffle_question_options(q, rng) for q in selected[:clean_rounds]]

    return _fallback_custom_questions(norm_topic or "General", clean_rounds, rng)


def build_quiz_pstate(
    mission: dict[str, Any],
    seed: int,
    difficulty: str = "normal",
) -> dict[str, Any]:
    """Build initial `puzzles['quiz']` state saved into `initial_state` at game start."""
    topic = _clean_text(mission.get("topic") or "Networking")[:40] or "Networking"
    try:
        rounds = int(mission.get("rounds", 5))
    except (TypeError, ValueError):
        rounds = 5
    if rounds not in (3, 5, 7):
        rounds = 5
    relaxed = bool(mission.get("relaxed", False))

    custom_questions = mission.get("questions")
    if isinstance(custom_questions, list) and len(custom_questions) >= rounds:
        rng = random.Random(seed)  # noqa: S311
        questions = [
            upgrade_split_question_card(
                _shuffle_question_options(_to_internal_question(q), rng), topic
            )
            for q in custom_questions[:rounds]
        ]
        for idx, card in enumerate(questions):
            card["is_final_gate"] = idx == rounds - 1
    else:
        split_questions = generate_questions(topic, rounds, seed, difficulty=difficulty)
        questions = build_expedition_rounds(topic, rounds, seed, difficulty, split_questions)

    return {
        "status": "pending",
        "topic": topic,
        "rounds": rounds,
        "relaxed": relaxed,
        "atlas": get_atlas_meta(topic),
        "current_round": 0,
        "correct_count": 0,
        "wrong_in_round": 0,
        "beat": "briefing",
        "sync_streak": 0,
        "sync_bonus_available": False,
        "knowledge_score": 0,
        "double_down_round": False,
        "strong_hints_used": 0,
        "hint_used_round": False,
        "hint_level_round": 0,
        "unlocked_hints_round": [],
        "eliminated_options": [],
        "locked_pairs": {},
        "pair_tries_left": 3,
        "chain_right_count": None,
        "review_used_round": False,
        "last_reveal": None,
        "concept_cards": [],
        "history": [],
        "public": {
            "topic": topic,
            "rounds": rounds,
            "relaxed": relaxed,
        },
        "secrets": {
            "questions": questions,
        },
    }
