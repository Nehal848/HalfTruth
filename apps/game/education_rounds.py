"""Multi-format Education round cards, Caesar/shuffle derivation, and strict validators."""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

ROUND_FORMATS = (
    "split_question",
    "half_truth",
    "decode_term",
    "odd_one_out",
    "match_pairs",
    "order_chain",
)

FORMAT_LABELS: dict[str, str] = {
    "split_question": "Split Question",
    "half_truth": "Half-Truth Detector",
    "decode_term": "Decode the Term",
    "odd_one_out": "Odd One Out",
    "match_pairs": "Match Pairs",
    "order_chain": "Order the Chain",
}

FORMAT_MULTIPLIERS: dict[str, float] = {
    "split_question": 1.0,
    "half_truth": 1.0,
    "decode_term": 1.0,
    "odd_one_out": 1.0,
    "match_pairs": 1.5,
    "order_chain": 1.5,
}

HALF_TRUTH_VERDICTS = [
    "First half false",
    "Second half false",
    "Both true",
    "Both false",
]

ATLAS_THEMES: dict[str, dict[str, str]] = {
    "networking": {
        "setting": "The Packet City",
        "illustration": "Isometric circuit city with cable routes",
        "gate_theme": "Routers, ports, protocols",
    },
    "cybersecurity": {
        "setting": "The Glass Fortress",
        "illustration": "Shield grid and watchtowers",
        "gate_theme": "Threats, defences, keys",
    },
    "python": {
        "setting": "The Script Library",
        "illustration": "Floating scrolls of code",
        "gate_theme": "Syntax, bugs, data",
    },
    "biology": {
        "setting": "The Living Lab",
        "illustration": "Cells, vessels, organs",
        "gate_theme": "Systems and processes",
    },
    "history": {
        "setting": "The Lost Archive",
        "illustration": "Parchment map and seals",
        "gate_theme": "Events, people, causes",
    },
    "custom": {
        "setting": "The Open Atlas",
        "illustration": "Charted expedition atlas",
        "gate_theme": "Explore your custom topic",
    },
}

ROUNDS_DIR = Path(settings.BASE_DIR) / "content" / "rounds"


@lru_cache(maxsize=8)
def load_round_bank(topic_id: str) -> dict[str, Any]:
    """Load curated multi-format round cards JSON for `topic_id`."""
    norm = str(topic_id or "").strip().lower()
    path = ROUNDS_DIR / f"{norm}.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def get_atlas_meta(topic: str) -> dict[str, str]:
    """Return Atlas Expedition setting, illustration hint, and gate theme for a topic."""
    norm = str(topic or "").strip().lower()
    meta = dict(ATLAS_THEMES.get(norm, ATLAS_THEMES["custom"]))
    meta["topic_id"] = norm if norm in ATLAS_THEMES and norm != "custom" else "custom"
    meta["topic_label"] = str(topic or "General").strip()[:40] or "General"
    return meta


def caesar_encrypt(text: str, shift: int) -> str:
    """Apply uppercase Caesar shift over A-Z, keeping spaces/hyphens intact."""
    out: list[str] = []
    for ch in text.upper():
        if "A" <= ch <= "Z":
            offset = (ord(ch) - ord("A") + shift) % 26
            out.append(chr(ord("A") + offset))
        else:
            out.append(ch)
    return "".join(out)


def validate_round_card(card: dict[str, Any]) -> tuple[bool, str]:
    """Validate structure and anti-leak invariants for a round card in Formats 1..6."""
    fmt = str(card.get("format", ""))
    if fmt not in ROUND_FORMATS:
        return False, f"unknown_format:{fmt}"
    if not isinstance(card.get("recap"), str) or len(card["recap"].strip()) < 8:
        return False, "invalid_recap"
    concept = card.get("concept")
    if not isinstance(concept, dict) or not concept.get("title") or not concept.get("one_line"):
        return False, "invalid_concept"
    ladder = card.get("hint_ladder")
    if not isinstance(ladder, list) or len(ladder) < 2:
        return False, "invalid_hint_ladder"

    if fmt == "split_question":
        analyst = card.get("analyst", {})
        agent = card.get("agent", {})
        opts = agent.get("options", [])
        ans = card.get("answer")
        if not analyst.get("question") or not isinstance(opts, list) or len(opts) < 2:
            return False, "invalid_split_question"
        if not isinstance(ans, int) or not (0 <= ans < len(opts)):
            return False, "invalid_split_answer"
    elif fmt == "half_truth":
        c1 = card.get("analyst", {}).get("claim_1", "")
        c2 = card.get("hacker", {}).get("claim_2", "")
        ans = card.get("answer")
        if not c1 or not c2 or not isinstance(ans, int) or not (0 <= ans <= 3):
            return False, "invalid_half_truth"
    elif fmt == "decode_term":
        defn = card.get("analyst", {}).get("definition", "")
        ans = str(card.get("answer", "")).strip()
        if len(defn) < 8 or not (2 <= len(ans) <= 20):
            return False, "invalid_decode_term"
    elif fmt == "odd_one_out":
        rule = card.get("analyst", {}).get("rule", "")
        items = card.get("agent", {}).get("items", [])
        flags = card.get("hacker", {}).get("sensor_flags", [])
        ans = card.get("answer", [])
        if (
            not rule
            or len(items) != 6
            or len(flags) != 3
            or not isinstance(ans, list)
            or len(ans) != 2
            or len(set(ans)) != 2
            or any(not (0 <= int(i) < 6) for i in ans)
        ):
            return False, "invalid_odd_one_out"
    elif fmt == "match_pairs":
        terms = card.get("analyst", {}).get("terms", [])
        defs = card.get("agent", {}).get("definitions", [])
        hints = card.get("hacker", {}).get("pair_hints", [])
        ans = card.get("answer", [])
        if len(terms) != 4 or len(defs) != 4 or len(hints) < 2 or len(ans) != 4:
            return False, "invalid_match_pairs"
    elif fmt == "order_chain":
        rule = card.get("analyst", {}).get("process_rule", "")
        steps = card.get("agent", {}).get("steps", [])
        hk = card.get("hacker", {})
        ans = card.get("answer", [])
        if (
            not rule
            or len(steps) != 4
            or not hk.get("first_step")
            or not hk.get("last_step")
            or len(ans) != 4
        ):
            return False, "invalid_order_chain"

    return True, ""


def upgrade_split_question_card(raw_q: dict[str, Any], topic: str) -> dict[str, Any]:
    """Convert an internal Split Question dict into a unified multi-format round card."""
    opts = list(raw_q.get("o") or raw_q.get("options") or [])
    ans = int(raw_q["a"] if "a" in raw_q else raw_q["correct_index"])
    stem = str(raw_q.get("q") or raw_q.get("stem") or "")
    clue = str(raw_q.get("c") or raw_q.get("clue") or "")
    exp = str(raw_q.get("exp") or raw_q.get("explanation") or "")
    tags = list(raw_q.get("tags") or [topic])
    primary_tag = str(tags[0] if tags else topic)

    wrong_indices = [i for i in range(len(opts)) if i != ans]
    narrow_note = (
        f"Eliminate options clearly unrelated to {primary_tag}."
        if len(opts) > 2
        else "Test both truth values against the core definition."
    )
    strong_note = (
        f"Look closely at why '{opts[ans][:18]}...' matches: {clue}"
        if len(opts[ans]) > 22
        else f"Focus directly on the core {primary_tag} concept ({clue})."
    )
    if opts[ans].lower() in strong_note.lower():
        strong_note = f"Pinpoint the {primary_tag} mechanism pointed out by: {clue}"

    return {
        "id": str(raw_q.get("id", "")),
        "topic": str(raw_q.get("topic") or topic),
        "format": "split_question",
        "difficulty": int(raw_q.get("difficulty", 2)),
        "tags": tags,
        "source": str(raw_q.get("source", "curated")),
        "reviewed": bool(raw_q.get("reviewed", True)),
        "analyst": {"question": stem},
        "hacker": {"clue": clue},
        "agent": {"options": opts},
        "answer": ans,
        "narrow_indices": wrong_indices[: max(0, len(opts) // 2)],
        "hint_ladder": [clue, narrow_note, strong_note],
        "recap": exp,
        "concept": {
            "title": primary_tag if len(primary_tag) >= 3 else topic,
            "one_line": exp[:140],
            "illustration": str(topic).strip().lower(),
        },
        # Backwards-compatible fields for split_question consumers/tests
        "q": stem,
        "c": clue,
        "o": opts,
        "a": ans,
        "exp": exp,
    }


def _derive_card(card: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    """Deterministically shuffle options/steps/items and compute Caesar ciphers per seed."""
    item = json.loads(json.dumps(card))
    fmt = item["format"]

    if fmt == "half_truth":
        c1 = item["analyst"]["claim_1"]
        c2 = item["hacker"]["claim_2"]
        item["o"] = list(HALF_TRUTH_VERDICTS)
        item["a"] = int(item["answer"])
        item["q"] = c1
        item["c"] = f"{c2} [{item['hacker'].get('source_note', 'Source Archive')}]"
        item["exp"] = item["recap"]
        item["agent"] = {"options": list(HALF_TRUTH_VERDICTS)}
        wrong = [i for i in range(4) if i != item["a"]]
        rng.shuffle(wrong)
        item["narrow_indices"] = wrong[:2]
        return item

    if fmt == "decode_term":
        ans_clean = str(item["answer"]).strip().upper()
        shift = rng.randint(1, 9)
        ciphertext = caesar_encrypt(ans_clean, shift)
        item["answer"] = ans_clean
        item["analyst"]["letter_count"] = len(ans_clean)
        item["hacker"] = {
            "ciphertext": ciphertext,
            "shift": shift,
            "clue": f"Caesar shift +{shift} on '{ciphertext}'",
        }
        item["agent"] = {"letter_count": len(ans_clean)}
        item["q"] = f"{item['analyst']['definition']} ({len(ans_clean)} letters)"
        item["c"] = item["hacker"]["clue"]
        item["exp"] = item["recap"]
        return item

    if fmt == "odd_one_out":
        orig_items = list(item["agent"]["items"])
        orig_ans = {int(i) for i in item["answer"]}
        orig_flags = {int(i) for i in item["hacker"]["sensor_flags"]}
        perm = list(range(len(orig_items)))
        rng.shuffle(perm)
        item["agent"]["items"] = [orig_items[i] for i in perm]
        item["answer"] = sorted(new_i for new_i, old_i in enumerate(perm) if old_i in orig_ans)
        item["hacker"]["sensor_flags"] = sorted(
            new_i for new_i, old_i in enumerate(perm) if old_i in orig_flags
        )
        # Keep non-outliers that are NOT in answer as narrow candidates
        valid_candidates = [i for i in range(6) if i not in item["answer"]]
        rng.shuffle(valid_candidates)
        item["narrow_indices"] = sorted(valid_candidates[:2])
        item["q"] = item["analyst"]["rule"]
        item["c"] = "Sensors flagged indices: " + ", ".join(
            str(i + 1) for i in item["hacker"]["sensor_flags"]
        )
        item["exp"] = item["recap"]
        return item

    if fmt == "match_pairs":
        orig_terms = list(item["analyst"]["terms"])
        orig_defs = list(item["agent"]["definitions"])
        orig_pairs = list(item["answer"])  # orig_pairs[def_i] = term_i
        def_perm = list(range(4))
        rng.shuffle(def_perm)
        if def_perm == [0, 1, 2, 3]:
            def_perm = [1, 0, 3, 2]
        item["analyst"]["terms"] = orig_terms
        item["agent"]["definitions"] = [orig_defs[old_d] for old_d in def_perm]
        item["answer"] = [int(orig_pairs[old_d]) for old_d in def_perm]
        item["q"] = "Match all 4 terms to their definitions."
        item["c"] = " · ".join(item["hacker"].get("pair_hints", []))
        item["exp"] = item["recap"]
        return item

    if fmt == "order_chain":
        orig_steps = list(item["agent"]["steps"])
        perm = list(range(4))
        rng.shuffle(perm)
        if perm == [0, 1, 2, 3]:
            perm = [2, 0, 3, 1]
        # Displayed list: shuffled[k] = orig_steps[perm[k]]
        # Agent submits sequence of displayed indices [k0, k1, k2, k3] forming canonical [0, 1, 2, 3]
        item["agent"]["steps"] = [orig_steps[old_i] for old_i in perm]
        pos_of_canonical = {old_i: disp_i for disp_i, old_i in enumerate(perm)}
        item["answer"] = [pos_of_canonical[c] for c in range(4)]
        item["q"] = item["analyst"]["process_rule"]
        item["c"] = f"First: {item['hacker']['first_step']} | Last: {item['hacker']['last_step']}"
        item["exp"] = item["recap"]
        return item

    return item


def _custom_multi_format_cards(topic: str, rng: random.Random) -> list[dict[str, Any]]:
    """Deterministic multi-format cards for custom topics (Formats 2, 3, 4)."""
    clean_topic = str(topic or "General").strip()[:40] or "General"
    short_word = "".join(ch for ch in clean_topic.upper() if "A" <= ch <= "Z")[:8] or "ATLAS"
    raw = [
        {
            "id": "custom-ht-01",
            "topic": clean_topic,
            "format": "half_truth",
            "difficulty": 1,
            "source": "generated",
            "reviewed": False,
            "analyst": {
                "claim_1": f"Understanding core invariants of {clean_topic} reduces preventable errors..."
            },
            "hacker": {
                "claim_2": "...so verifying live evidence before acting is unnecessary.",
                "source_note": "Open Atlas log",
            },
            "answer": 1,
            "hint_ladder": [
                "Check whether verification can ever be skipped safely.",
                "One half stresses principles, the other skips verification.",
                "Principles matter (true), but live verification stays essential (second false).",
            ],
            "recap": f"Even with strong {clean_topic} theory, teams verify live evidence before acting.",
            "concept": {
                "title": f"{clean_topic} Invariants",
                "one_line": "Combine principles with live observation.",
                "illustration": "custom",
            },
        },
        {
            "id": "custom-dec-01",
            "topic": clean_topic,
            "format": "decode_term",
            "difficulty": 2,
            "source": "generated",
            "reviewed": False,
            "analyst": {
                "definition": f"Topic keyword representing the active expedition domain: {clean_topic}."
            },
            "answer": short_word if len(short_word) >= 3 else "ATLAS",
            "hint_ladder": [
                "Apply the Hacker's shift key backward through A-Z.",
                "Think of the expedition topic header itself.",
                "Shift each cipher letter left by the shift value.",
            ],
            "recap": "Decoding ciphered clues connects Hacker telemetry with Analyst definitions.",
            "concept": {
                "title": "Cipher Decoding",
                "one_line": "Apply inverse shifts across alphabetic coordinates.",
                "illustration": "custom",
            },
        },
        {
            "id": "custom-odd-01",
            "topic": clean_topic,
            "format": "odd_one_out",
            "difficulty": 2,
            "source": "generated",
            "reviewed": False,
            "analyst": {"rule": f"Select the 2 habits that HARM accurate {clean_topic} teamwork."},
            "agent": {
                "items": [
                    "Read rules aloud clearly",
                    "Guess blindly without telemetry",
                    "Cross-check contradicting clues",
                    "Skip verification steps",
                    "Note edge constraints",
                    "Confirm before committing",
                ]
            },
            "hacker": {"sensor_flags": [1, 3, 4]},
            "answer": [1, 3],
            "hint_ladder": [
                "Four items reflect rigorous collaborative analysis.",
                "Spot the two rushed shortcuts.",
                "Blind guessing and skipping verification harm accuracy.",
            ],
            "recap": "Systematic communication outperforms blind guessing under time pressure.",
            "concept": {
                "title": "Structured Reasoning",
                "one_line": "Verify hypotheses collaboratively before locking actions.",
                "illustration": "custom",
            },
        },
    ]
    return [_derive_card(c, rng) for c in raw]


def choose_format_schedule(rounds: int, rng: random.Random, *, is_preset: bool) -> list[str]:
    """Select an alternating format sequence starting with Split Question & Half-Truth Detector."""
    if rounds <= 0:
        return []
    if is_preset:
        # Round 0 = split_question (gentle start & API continuity), Round 1 = half_truth (signature)
        pool = ["decode_term", "odd_one_out", "match_pairs", "order_chain"]
        rng.shuffle(pool)
        base = ["split_question", "half_truth", *pool, "split_question"]
    else:
        pool = ["decode_term", "odd_one_out"]
        rng.shuffle(pool)
        base = [
            "split_question",
            "half_truth",
            *pool,
            "split_question",
            "half_truth",
            "decode_term",
        ]

    schedule: list[str] = []
    for fmt in base:
        if len(schedule) >= rounds:
            break
        if schedule and schedule[-1] == fmt:
            continue
        schedule.append(fmt)
    return schedule[:rounds]


def build_expedition_rounds(
    topic: str,
    rounds: int,
    seed: int,
    difficulty: str,
    split_questions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Assemble `rounds` multi-format Expedition Gate cards ordered cleanly by tier."""
    rng = random.Random(f"{seed}:atlas:{rounds}")  # noqa: S311
    norm_topic = str(topic or "").strip().lower()
    raw_bank = load_round_bank(norm_topic)
    is_preset = bool(raw_bank and raw_bank.get("cards"))

    format_seq = choose_format_schedule(rounds, rng, is_preset=is_preset)
    split_pool = [upgrade_split_question_card(q, topic) for q in split_questions]

    by_format: dict[str, list[dict[str, Any]]] = {}
    raw_cards = list(raw_bank.get("cards", [])) if is_preset else []
    for c in raw_cards:
        by_format.setdefault(c["format"], []).append(c)

    if not is_preset:
        for cc in _custom_multi_format_cards(topic, rng):
            by_format.setdefault(cc["format"], []).append(cc)

    for flist in by_format.values():
        rng.shuffle(flist)

    split_idx = 0
    selected: list[dict[str, Any]] = []
    for r_idx, fmt in enumerate(format_seq):
        is_final = r_idx == rounds - 1
        desired_diff = 3 if (is_final and difficulty != "easy") else (1 if r_idx == 0 else 2)

        if fmt == "split_question" or not by_format.get(fmt):
            if split_idx < len(split_pool):
                card = split_pool[split_idx]
                split_idx += 1
            else:
                card = upgrade_split_question_card(split_questions[0], topic)
        else:
            candidates = by_format[fmt]
            # Pick closest difficulty tier, pop to avoid repeats
            candidates.sort(key=lambda c: abs(int(c.get("difficulty", 2)) - desired_diff))
            raw_card = candidates.pop(0)
            card = _derive_card(raw_card, rng) if is_preset else raw_card

        card["is_final_gate"] = is_final
        selected.append(card)

    return selected
