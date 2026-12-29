"""Typed schemas and anti-leak validators for Shared Challenge Engine definitions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SUBJECT_IDS = ("networking", "cybersecurity", "python", "biology", "history")
MISSION_SUBJECT_CHOICES = (*SUBJECT_IDS, "mixed")

CHALLENGE_TYPES = (
    "topology_connect",
    "evidence_board",
    "code_repair",
    "diagram_hotspot",
    "sequence_arrange",
)

CHALLENGE_STATUSES = ("pending", "active", "solved", "failed", "expired")

DIFFICULTY_LEVELS = ("easy", "normal", "hard")

SUBJECT_META: dict[str, dict[str, str]] = {
    "networking": {
        "name": "Networking",
        "mission_title": "Restore the Network",
        "story": "The facility internal network collapsed. Reconnect routers, switches, and servers to restore control-room comms.",
        "learning_objective": "Understand IP addressing, subnets, routers, switches, topologies, and packet routing.",
        "accent": "#00e5ff",
    },
    "cybersecurity": {
        "name": "Cybersecurity",
        "mission_title": "Find the Intruder",
        "story": "An unauthorized intruder compromised security systems. Investigate logs, isolate threats, and harden access.",
        "learning_objective": "Understand forensics, phishing indicators, access control, passwords, encryption, and incident response.",
        "accent": "#ff5d8f",
    },
    "python": {
        "name": "Python",
        "mission_title": "Repair the Code",
        "story": "Automation controllers halted due to logic and syntax defects. Trace the broken Python modules and restore safe execution.",
        "learning_objective": "Understand Python syntax, variables, conditionals, loops, functions, and safe debugging.",
        "accent": "#34f5a1",
    },
    "biology": {
        "name": "Biology",
        "mission_title": "Save the Life Support System",
        "story": "Simulated bio-containment and life-support monitors are failing. Inspect lab records and biological systems to stabilize them.",
        "learning_objective": "Understand cell structures, organelles, DNA base pairing, organ systems, and experimental interpretation.",
        "accent": "#2fd3c0",
    },
    "history": {
        "name": "History",
        "mission_title": "Decode the Past",
        "story": "The historical research vault is locked. Cross-reference documents, maps, artifacts, and timelines to unseal the archive.",
        "learning_objective": "Understand historical chronology, primary source interpretation, civilizations, geography, and classical ciphers.",
        "accent": "#f2b84b",
    },
    "mixed": {
        "name": "Mixed Mission",
        "mission_title": "Full Facility Rescue",
        "story": "Multiple research sectors failed simultaneously. Coordinate across Networking, Cybersecurity, Python, Biology, and History.",
        "learning_objective": "Apply multi-disciplinary reasoning and role-based communication across five STEM & Humanities domains.",
        "accent": "#8f7cff",
    },
}

_FORBIDDEN_PUBLIC_KEYS = frozenset(
    {
        "secrets",
        "answer",
        "answer_key",
        "solution",
        "validation_rules",
        "expected_edges",
        "expected_selected",
        "expected_choice",
        "expected_order",
        "expected_mapping",
        "expected_output",
    }
)


@dataclass(frozen=True)
class ChallengeDefinition:
    """Immutable definition for one interactive System Rescue challenge."""

    id: str
    subject: str
    title: str
    description: str
    story: str
    difficulty: str
    learning_objectives: list[str]
    challenge_type: str
    initial_data: dict[str, Any]
    role_clues: dict[str, Any]
    permitted_actions: list[str]
    validation_rules: dict[str, Any]
    success_condition: str
    failure_condition: str
    hint_data: list[str]
    explanation: str
    source: str
    version: int = 1
    disclaimer: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize ONLY non-secret metadata safe for team/public inspection."""
        return {
            "id": self.id,
            "subject": self.subject,
            "title": self.title,
            "description": self.description,
            "story": self.story,
            "difficulty": self.difficulty,
            "learning_objectives": list(self.learning_objectives),
            "challenge_type": self.challenge_type,
            "initial_data": dict(self.initial_data),
            "permitted_actions": list(self.permitted_actions),
            "success_condition": self.success_condition,
            "failure_condition": self.failure_condition,
            "disclaimer": self.disclaimer,
            "version": self.version,
        }


def validate_challenge_dict(raw: dict[str, Any]) -> ChallengeDefinition:
    """Validate and normalize a raw JSON challenge definition; raise ValueError if invalid."""
    if not isinstance(raw, dict):
        raise ValueError("Challenge definition must be a dict.")

    cid = str(raw.get("id", "")).strip()
    subject = str(raw.get("subject", "")).strip().lower()
    ctype = str(raw.get("challenge_type", "")).strip()
    difficulty = str(raw.get("difficulty", "normal")).strip().lower()

    if not cid:
        raise ValueError("Challenge missing 'id'.")
    if subject not in SUBJECT_IDS:
        raise ValueError(f"Challenge {cid}: invalid subject '{subject}'.")
    if ctype not in CHALLENGE_TYPES:
        raise ValueError(f"Challenge {cid}: invalid challenge_type '{ctype}'.")
    if difficulty not in DIFFICULTY_LEVELS:
        raise ValueError(f"Challenge {cid}: invalid difficulty '{difficulty}'.")

    title = str(raw.get("title", "")).strip()
    description = str(raw.get("description", "")).strip()
    story = str(raw.get("story", "")).strip()
    explanation = str(raw.get("explanation", "")).strip()
    source = str(raw.get("source", "")).strip()
    if not title or not description or not story or not explanation or not source:
        raise ValueError(
            f"Challenge {cid}: title, description, story, explanation, and source are required."
        )

    initial_data = raw.get("initial_data")
    role_clues = raw.get("role_clues")
    validation_rules = raw.get("validation_rules")
    hints = raw.get("hint_data")
    objectives = raw.get("learning_objectives")
    permitted = raw.get("permitted_actions") or [
        "rescue_inspect",
        "rescue_connect",
        "rescue_submit",
    ]

    if not isinstance(initial_data, dict):
        raise ValueError(f"Challenge {cid}: initial_data must be a dict.")
    for bad_key in _FORBIDDEN_PUBLIC_KEYS:
        if bad_key in initial_data:
            raise ValueError(
                f"Challenge {cid}: initial_data must not contain private key '{bad_key}'."
            )

    if not isinstance(role_clues, dict):
        raise ValueError(f"Challenge {cid}: role_clues must be a dict.")
    if not all(r in role_clues for r in ("hacker", "analyst", "agent")):
        raise ValueError(
            f"Challenge {cid}: role_clues must define 'hacker', 'analyst', and 'agent'."
        )

    if not isinstance(validation_rules, dict) or not validation_rules:
        raise ValueError(f"Challenge {cid}: validation_rules must be a non-empty dict.")
    if not isinstance(hints, list) or len(hints) < 3:
        raise ValueError(f"Challenge {cid}: hint_data must have at least 3 progressive hints.")
    if not isinstance(objectives, list) or not objectives:
        raise ValueError(f"Challenge {cid}: learning_objectives must be a non-empty list.")

    return ChallengeDefinition(
        id=cid,
        subject=subject,
        title=title,
        description=description,
        story=story,
        difficulty=difficulty,
        learning_objectives=[str(x).strip() for x in objectives if str(x).strip()],
        challenge_type=ctype,
        initial_data=dict(initial_data),
        role_clues=dict(role_clues),
        permitted_actions=[str(x).strip() for x in permitted],
        validation_rules=dict(validation_rules),
        success_condition=str(raw.get("success_condition") or "Submit the verified configuration."),
        failure_condition=str(raw.get("failure_condition") or "Wrong submissions incur a strike."),
        hint_data=[str(h).strip() for h in hints[:3]],
        explanation=explanation,
        source=source,
        version=int(raw.get("version", 1)),
        disclaimer=str(raw.get("disclaimer", "")).strip(),
    )
