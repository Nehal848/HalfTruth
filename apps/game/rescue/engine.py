"""Shared Challenge Engine orchestrating Mission: System Rescue lifecycle, hints, and progress."""

from __future__ import annotations

import copy
import random
from typing import Any

from django.conf import settings

from apps.game.puzzles.base import InvalidPayload, RuleError
from apps.game.rescue.registry import ChallengeRegistry
from apps.game.rescue.schemas import SUBJECT_META
from apps.game.rescue.validator import ChallengeValidator


class ChallengeProgressService:
    """Manages ordered challenge progression states: pending -> active -> solved/failed -> next."""

    @staticmethod
    def advance(pstate: dict[str, Any], *, solved: bool, outcome_note: str) -> None:
        challenges = pstate["secrets"]["challenges"]
        idx = int(pstate.get("current_index", 0))
        ch = challenges[idx]

        pstate["challenge_states"][idx] = "solved" if solved else "failed"
        if solved:
            pstate["solved_count"] = int(pstate.get("solved_count", 0)) + 1
            pstate["score"] = int(pstate.get("score", 0)) + 150
        else:
            pstate["failed_count"] = int(pstate.get("failed_count", 0)) + 1

        recap_entry = {
            "index": idx + 1,
            "id": ch["id"],
            "subject": ch["subject"],
            "title": ch["title"],
            "challenge_type": ch["challenge_type"],
            "solved": solved,
            "explanation": ch["explanation"],
            "source": ch["source"],
            "learning_objectives": list(ch.get("learning_objectives", [])),
            "note": outcome_note,
        }
        pstate.setdefault("results", []).append(recap_entry)
        pstate["last_explanation"] = recap_entry

        next_idx = idx + 1
        if next_idx >= len(challenges):
            pstate["current_index"] = next_idx
            pstate["status"] = "solved"
            pstate["phase"] = "completed"
        else:
            pstate["current_index"] = next_idx
            pstate["challenge_states"][next_idx] = "active"
            pstate["unlocked_hints"] = []
            pstate["inspected_cmds"] = []
            pstate["revealed_terminal"] = []
            pstate["draft"] = ChallengeEngine.initial_draft_for(challenges[next_idx])
            pstate["phase"] = "active"


class ChallengeHintService:
    """Progressive non-spoiler hint ladder bounded by difficulty budgets."""

    @staticmethod
    def reveal_next_hint(pstate: dict[str, Any], difficulty: str) -> dict[str, Any]:
        hints_left = int(pstate.get("hints_left", 0))
        if hints_left <= 0:
            raise RuleError("No hints remaining for this mission.", code="insufficient_resources")

        challenges = pstate["secrets"]["challenges"]
        idx = int(pstate.get("current_index", 0))
        if not (0 <= idx < len(challenges)):
            raise RuleError("No active challenge.", code="challenge_not_active")

        ch = challenges[idx]
        hint_pool = ch.get("hint_data", [])
        unlocked = list(pstate.get("unlocked_hints", []))
        if len(unlocked) >= len(hint_pool):
            raise RuleError(
                "All hints for this challenge are already unlocked.", code="insufficient_resources"
            )

        next_level = len(unlocked) + 1
        hint_text = str(hint_pool[next_level - 1])
        unlocked.append(hint_text)
        pstate["unlocked_hints"] = unlocked
        pstate["hints_left"] = hints_left - 1
        pstate["hints_used"] = int(pstate.get("hints_used", 0)) + 1

        cost_s = int(getattr(settings, "HT_RESCUE_HINT_COST_S", {}).get(difficulty, 10))
        return {
            "cmd": "hint",
            "level": next_level,
            "hint": hint_text,
            "hints_left": pstate["hints_left"],
            "hint_cost_s": cost_s,
        }


class ChallengeEventService:
    """Formats public sanitized telemetry summaries for System Rescue events."""

    @staticmethod
    def summarize_feedback(action: str, feedback: dict[str, Any]) -> str:
        if action == "rescue_start":
            return "Team acknowledged challenge briefing"
        if action == "rescue_inspect":
            return f"Inspected '{feedback.get('command', 'telemetry')}'"
        if action == "rescue_connect":
            return "Updated interactive workspace state"
        if action == "rescue_submit":
            ch_num = feedback.get("challenge_number", "?")
            tot = feedback.get("total_challenges", "?")
            res = "restored" if feedback.get("correct") else "failed check"
            return f"Challenge {ch_num}/{tot}: {res}"
        if action == "rescue_hint":
            return f"Unlocked Hint #{feedback.get('level', 1)}"
        if action == "rescue_support":
            return f"Coordinator deployed {feedback.get('kind', 'support')}"
        return f"System Rescue: {action}"


class ChallengeEngine:
    """Unified engine managing all 5 Mission: System Rescue subjects and interactive types."""

    @staticmethod
    def initial_draft_for(challenge: dict[str, Any]) -> dict[str, Any]:
        ctype = challenge.get("challenge_type")
        init_data = challenge.get("initial_data", {})
        if ctype == "topology_connect":
            return {
                "edges": [list(pair) for pair in init_data.get("initial_edges", [])],
                "assignments": dict(init_data.get("initial_assignments", {})),
            }
        if ctype == "evidence_board":
            return {"selected_ids": [], "action_id": ""}
        if ctype == "code_repair":
            return {
                "bug_line": None,
                "fix_id": "",
                "output_text": "",
                "line_order": [str(ln["id"]) for ln in init_data.get("code_lines", [])],
            }
        if ctype == "diagram_hotspot":
            return {"mapping": {}}
        if ctype == "sequence_arrange":
            return {
                "order": [str(item["id"]) for item in init_data.get("items", [])],
                "cipher_text": "",
            }
        return {}

    @staticmethod
    def build_pstate(
        *,
        subject: str,
        count: int,
        difficulty: str,
        rng: random.Random,
    ) -> dict[str, Any]:
        challenges = ChallengeRegistry.select_challenges(subject, count, difficulty, rng)
        hint_budget = int(getattr(settings, "HT_RESCUE_HINTS", {}).get(difficulty, 2))
        states = ["active" if i == 0 else "pending" for i in range(len(challenges))]
        first_draft = ChallengeEngine.initial_draft_for(challenges[0]) if challenges else {}
        return {
            "subject": subject,
            "status": "active",
            "phase": "active",
            "current_index": 0,
            "challenge_states": states,
            "solved_count": 0,
            "failed_count": 0,
            "hints_used": 0,
            "hints_left": hint_budget,
            "support_left": 2 if difficulty != "hard" else 1,
            "unlocked_hints": [],
            "inspected_cmds": [],
            "revealed_terminal": [],
            "draft": first_draft,
            "last_explanation": None,
            "results": [],
            "score": 0,
            "secrets": {
                "challenges": challenges,
            },
        }

    @staticmethod
    def handle_action(
        pstate: dict[str, Any],
        *,
        role: str,
        action: str,
        payload: dict[str, Any],
        difficulty: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        new_pstate = copy.deepcopy(pstate)
        if new_pstate.get("status") == "solved":
            raise RuleError(
                "All mission challenges are already complete.", code="challenge_already_solved"
            )

        challenges = new_pstate["secrets"]["challenges"]
        idx = int(new_pstate.get("current_index", 0))
        if not (0 <= idx < len(challenges)):
            raise RuleError("No active challenge.", code="challenge_not_active")
        ch = challenges[idx]

        if action == "rescue_start":
            new_pstate["last_explanation"] = None
            new_pstate["phase"] = "active"
            return new_pstate, {"result": "started", "challenge_number": idx + 1}

        if action == "rescue_inspect":
            cmd = str(payload.get("command", "")).strip().lower()
            h_clues = ch.get("role_clues", {}).get("hacker", {})
            cmd_map = h_clues.get("commands", {})
            if not cmd or cmd == "help":
                avail = sorted(cmd_map.keys()) if isinstance(cmd_map, dict) else []
                return new_pstate, {
                    "result": "help",
                    "command": "help",
                    "commands": avail,
                    "output": f"Available diagnostic commands: {', '.join(avail) or 'status'}",
                }
            if isinstance(cmd_map, dict) and cmd in cmd_map:
                out_text = str(cmd_map[cmd])
                revealed = list(new_pstate.get("revealed_terminal", []))
                entry = {"cmd": cmd, "output": out_text}
                if entry not in revealed:
                    revealed.append(entry)
                new_pstate["revealed_terminal"] = revealed
                inspected = list(new_pstate.get("inspected_cmds", []))
                if cmd not in inspected:
                    inspected.append(cmd)
                new_pstate["inspected_cmds"] = inspected
                return new_pstate, {"result": "inspected", "command": cmd, "output": out_text}
            raise InvalidPayload(f"Unknown diagnostic command '{cmd}'.")

        if action == "rescue_connect":
            draft = dict(new_pstate.get("draft", {}))
            ctype = ch["challenge_type"]
            if ctype == "topology_connect":
                if "edges" in payload:
                    edges = payload["edges"]
                    if not isinstance(edges, list) or len(edges) > 20:
                        raise InvalidPayload("Invalid edge list.")
                    draft["edges"] = [
                        [str(e[0]).strip(), str(e[1]).strip()]
                        for e in edges
                        if isinstance(e, (list, tuple)) and len(e) == 2
                    ]
                if "assignments" in payload and isinstance(payload["assignments"], dict):
                    draft["assignments"] = {
                        str(k).strip(): str(v).strip() for k, v in payload["assignments"].items()
                    }
            elif ctype == "evidence_board":
                if "selected_ids" in payload and isinstance(payload["selected_ids"], list):
                    draft["selected_ids"] = [str(x).strip() for x in payload["selected_ids"][:12]]
                if "action_id" in payload:
                    draft["action_id"] = str(payload["action_id"]).strip()
            elif ctype == "code_repair":
                if "bug_line" in payload:
                    draft["bug_line"] = payload["bug_line"]
                if "fix_id" in payload:
                    draft["fix_id"] = str(payload["fix_id"]).strip()
                if "output_text" in payload:
                    draft["output_text"] = str(payload["output_text"]).strip()[:120]
                if "line_order" in payload and isinstance(payload["line_order"], list):
                    draft["line_order"] = [str(x).strip() for x in payload["line_order"][:20]]
            elif ctype == "diagram_hotspot":
                if "mapping" in payload and isinstance(payload["mapping"], dict):
                    draft["mapping"] = {
                        str(k).strip(): str(v).strip() for k, v in payload["mapping"].items()
                    }
            elif ctype == "sequence_arrange":
                if "order" in payload and isinstance(payload["order"], list):
                    draft["order"] = [str(x).strip() for x in payload["order"][:12]]
                if "cipher_text" in payload:
                    draft["cipher_text"] = str(payload["cipher_text"]).strip()[:80]
            new_pstate["draft"] = draft
            return new_pstate, {"result": "updated"}

        if action == "rescue_hint":
            fb = ChallengeHintService.reveal_next_hint(new_pstate, difficulty)
            return new_pstate, fb

        if action == "rescue_submit":
            outcome = ChallengeValidator.validate_submission(ch, payload)
            if outcome.correct:
                ChallengeProgressService.advance(
                    new_pstate, solved=True, outcome_note=outcome.diagnostic
                )
                return new_pstate, {
                    "result": "solved",
                    "correct": True,
                    "challenge_number": idx + 1,
                    "total_challenges": len(challenges),
                    "diagnostic": outcome.diagnostic,
                    "explanation": ch["explanation"],
                    "score": new_pstate["score"],
                }
            # Strike on incorrect submission
            return new_pstate, {
                "result": "strike",
                "correct": False,
                "challenge_number": idx + 1,
                "total_challenges": len(challenges),
                "diagnostic": outcome.diagnostic,
            }

        if action == "rescue_support":
            support_left = int(new_pstate.get("support_left", 0))
            if support_left <= 0:
                raise RuleError("No emergency support charges left.", code="insufficient_resources")
            kind = str(payload.get("kind", "stabilize")).strip().lower()
            if kind not in ("stabilize", "isolate", "restart"):
                raise InvalidPayload("Support kind must be 'stabilize', 'isolate', or 'restart'.")
            new_pstate["support_left"] = support_left - 1
            return new_pstate, {
                "result": "support_used",
                "kind": kind,
                "bonus_s": 15 if kind == "stabilize" else 0,
                "support_left": new_pstate["support_left"],
            }

        raise InvalidPayload(f"Unsupported System Rescue action '{action}'.")

    @staticmethod
    def subject_summary(subject: str) -> dict[str, str]:
        return SUBJECT_META.get(subject, SUBJECT_META["networking"])
