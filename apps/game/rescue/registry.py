"""Subject module registry and challenge deck selection for Mission: System Rescue."""

from __future__ import annotations

import random
from typing import Any

from apps.game.rescue.bank import challenge_to_storage_dict, load_subject_challenges
from apps.game.rescue.schemas import (
    MISSION_SUBJECT_CHOICES,
    SUBJECT_IDS,
    SUBJECT_META,
    ChallengeDefinition,
)


class ChallengeRegistry:
    """Central plugin registry over the 5 System Rescue subject challenge banks."""

    @staticmethod
    def list_subjects() -> list[dict[str, str]]:
        return [{"id": sid, **SUBJECT_META[sid]} for sid in MISSION_SUBJECT_CHOICES]

    @staticmethod
    def get_subject_challenges(subject: str) -> tuple[ChallengeDefinition, ...]:
        return load_subject_challenges(subject)

    @staticmethod
    def select_challenges(
        subject: str,
        count: int,
        difficulty: str,
        rng: random.Random,
    ) -> list[dict[str, Any]]:
        """Deterministically pick `count` interactive challenges for a mission."""
        norm_subject = str(subject or "networking").strip().lower()
        if norm_subject not in MISSION_SUBJECT_CHOICES:
            norm_subject = "networking"
        target_count = max(3, min(7, int(count)))

        selected_defs: list[ChallengeDefinition] = []
        if norm_subject == "mixed":
            # Draw across distinct subjects cleanly without requiring all 5 when count < 5
            subjects_order = list(SUBJECT_IDS)
            rng.shuffle(subjects_order)
            pools: dict[str, list[ChallengeDefinition]] = {}
            for sid in subjects_order:
                cards = list(load_subject_challenges(sid))
                rng.shuffle(cards)
                # Prefer matching difficulty first
                cards.sort(key=lambda c: 0 if c.difficulty == difficulty else 1)
                pools[sid] = cards

            idx = 0
            while len(selected_defs) < target_count:
                sid = subjects_order[idx % len(subjects_order)]
                pool = pools[sid]
                if pool:
                    selected_defs.append(pool.pop(0))
                idx += 1
                if idx > 50 and not any(pools.values()):
                    break
        else:
            pool = list(load_subject_challenges(norm_subject))
            rng.shuffle(pool)
            # Sort so requested difficulty challenges appear early alongside varied challenge_types
            seen_types: set[str] = set()
            prioritized: list[ChallengeDefinition] = []
            rest: list[ChallengeDefinition] = []
            pool.sort(key=lambda c: 0 if c.difficulty == difficulty else 1)
            for item in pool:
                if item.challenge_type not in seen_types:
                    prioritized.append(item)
                    seen_types.add(item.challenge_type)
                else:
                    rest.append(item)
            combined = [*prioritized, *rest]
            selected_defs = combined[:target_count]

        return [challenge_to_storage_dict(c) for c in selected_defs]
