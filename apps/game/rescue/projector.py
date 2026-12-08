"""Strict server-side role whitelist projector for Mission: System Rescue."""

from __future__ import annotations

import copy
from typing import Any

from apps.game.rescue.schemas import SUBJECT_META


class ChallengeProjector:
    """Build zero-leak, per-role views from server-authoritative rescue state."""

    @staticmethod
    def project(pstate: dict[str, Any], role: str) -> dict[str, Any]:
        """Return ONLY fields `role` is authorized to view."""
        secrets = pstate.get("secrets", {})
        challenges = secrets.get("challenges", [])
        idx = int(pstate.get("current_index", 0))
        total = len(challenges)
        status = str(pstate.get("status", "pending"))
        challenge_states = list(pstate.get("challenge_states", []))
        subject = str(pstate.get("subject", "networking"))
        meta_info = SUBJECT_META.get(subject, SUBJECT_META["networking"])

        active_ch = challenges[idx] if 0 <= idx < total else None
        active_status = challenge_states[idx] if 0 <= idx < len(challenge_states) else "pending"

        out: dict[str, Any] = {
            "subject": subject,
            "mission_title": meta_info["mission_title"],
            "mission_story": meta_info["story"],
            "learning_objective": meta_info["learning_objective"],
            "status": status,
            "current_index": idx,
            "total_challenges": total,
            "challenge_states": list(challenge_states),
            "solved_count": int(pstate.get("solved_count", 0)),
            "failed_count": int(pstate.get("failed_count", 0)),
            "hints_used": int(pstate.get("hints_used", 0)),
            "hints_left": int(pstate.get("hints_left", 0)),
            "support_left": int(pstate.get("support_left", 0)),
            "unlocked_hints": list(pstate.get("unlocked_hints", [])),
            "inspected_cmds": list(pstate.get("inspected_cmds", [])),
            "draft": copy.deepcopy(pstate.get("draft", {})),
            "last_explanation": copy.deepcopy(pstate.get("last_explanation")),
            "results": copy.deepcopy(pstate.get("results", [])),
            "phase": str(pstate.get("phase", "active")),
            "score": int(pstate.get("score", 0)),
        }

        if active_ch is not None and status != "solved":
            clues = active_ch.get("role_clues", {})
            out["challenge"] = {
                "id": active_ch["id"],
                "subject": active_ch["subject"],
                "subject_name": SUBJECT_META.get(active_ch["subject"], meta_info)["name"],
                "title": active_ch["title"],
                "description": active_ch["description"],
                "story": active_ch["story"],
                "difficulty": active_ch["difficulty"],
                "learning_objectives": list(active_ch.get("learning_objectives", [])),
                "challenge_type": active_ch["challenge_type"],
                "status": active_status,
                "success_condition": active_ch["success_condition"],
                "failure_condition": active_ch["failure_condition"],
                "disclaimer": active_ch.get("disclaimer", ""),
                "permitted_actions": list(active_ch.get("permitted_actions", [])),
            }

            if role == "hacker":
                h_clues = copy.deepcopy(clues.get("hacker", {}))
                # Reveal progressive terminal scan results if unlocked
                revealed_logs = list(pstate.get("revealed_terminal", []))
                h_clues["terminal_outputs"] = revealed_logs
                out["role_data"] = h_clues
            elif role == "analyst":
                out["role_data"] = copy.deepcopy(clues.get("analyst", {}))
            elif role == "agent":
                # Agent receives ONLY interactive workspace schema (initial_data + agent instructions), never validation_rules
                out["role_data"] = copy.deepcopy(clues.get("agent", {}))
                out["workspace"] = copy.deepcopy(active_ch.get("initial_data", {}))
            elif role == "coordinator":
                out["role_data"] = copy.deepcopy(
                    clues.get("coordinator")
                    or {
                        "facility_note": "Monitor facility stability, reactor heat, and deploy emergency support tokens.",
                        "support_actions": ["stabilize", "isolate", "restart"],
                    }
                )
            elif role == "judge":
                out["role_data"] = copy.deepcopy(clues)
                out["workspace"] = copy.deepcopy(active_ch.get("initial_data", {}))
                out["validation_rules"] = copy.deepcopy(active_ch.get("validation_rules", {}))
                out["explanation"] = active_ch.get("explanation", "")
                out["source"] = active_ch.get("source", "")

        if status == "solved":
            # After full mission completion, reveal educational takeaways for all participants
            out["learning_summary"] = copy.deepcopy(pstate.get("results", []))

        return out
