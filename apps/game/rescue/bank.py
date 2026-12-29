"""Curated local JSON loader for Mission: System Rescue challenge banks."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

from apps.game.rescue.schemas import SUBJECT_IDS, ChallengeDefinition, validate_challenge_dict


def _rescue_dir() -> Path:
    return Path(settings.BASE_DIR) / "content" / "rescue"


@lru_cache(maxsize=16)
def load_subject_challenges(subject: str) -> tuple[ChallengeDefinition, ...]:
    """Load and validate all local JSON challenges for a subject."""
    norm = str(subject or "").strip().lower()
    if norm not in SUBJECT_IDS:
        raise ValueError(f"Unsupported System Rescue subject: {subject}")
    path = _rescue_dir() / f"{norm}.json"
    if not path.exists():
        raise FileNotFoundError(f"Missing System Rescue challenge bank: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("challenges", []) if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise ValueError(f"Challenge bank {path} must define a non-empty 'challenges' list.")
    validated: list[ChallengeDefinition] = []
    seen_ids: set[str] = set()
    for entry in items:
        cdef = validate_challenge_dict(entry)
        if cdef.subject != norm:
            raise ValueError(
                f"Challenge {cdef.id} has subject '{cdef.subject}' inside {norm}.json."
            )
        if cdef.id in seen_ids:
            raise ValueError(f"Duplicate challenge id '{cdef.id}' in {norm}.json.")
        seen_ids.add(cdef.id)
        validated.append(cdef)
    return tuple(validated)


def challenge_to_storage_dict(cdef: ChallengeDefinition) -> dict[str, Any]:
    """Convert validated ChallengeDefinition to immutable JSON-serializable state dict."""
    return {
        **cdef.to_public_dict(),
        "role_clues": dict(cdef.role_clues),
        "validation_rules": dict(cdef.validation_rules),
        "hint_data": list(cdef.hint_data),
        "explanation": cdef.explanation,
        "source": cdef.source,
    }
