"""Server-side validation engine for all Shared Challenge Engine archetypes (zero eval/exec)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ValidationOutcome:
    """Result returned by ChallengeValidator.validate."""

    correct: bool
    reason: str
    diagnostic: str


def _normalize_edges(edges: Any) -> list[tuple[str, str]]:
    if not isinstance(edges, list):
        raise ValueError("Edges must be a list of [source, target] pairs.")
    out: set[tuple[str, str]] = set()
    for pair in edges:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Each edge must be a [source, target] pair.")
        a = str(pair[0]).strip()
        b = str(pair[1]).strip()
        if not a or not b or a == b:
            raise ValueError("Edge endpoints must be two distinct node IDs.")
        lo, hi = (a, b) if a <= b else (b, a)
        out.add((lo, hi))
    return sorted(out)


class ChallengeValidator:
    """Deterministic, zero-execution backend validator for System Rescue challenges."""

    @staticmethod
    def validate_submission(
        challenge: dict[str, Any],
        payload: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate a Field Agent challenge submission against server-only rules."""
        ctype = str(challenge.get("challenge_type", ""))
        rules = challenge.get("validation_rules", {})

        if ctype == "topology_connect":
            return ChallengeValidator._validate_topology(rules, payload)
        if ctype == "evidence_board":
            return ChallengeValidator._validate_evidence(rules, payload)
        if ctype == "code_repair":
            return ChallengeValidator._validate_code_repair(rules, payload)
        if ctype == "diagram_hotspot":
            return ChallengeValidator._validate_diagram(rules, payload)
        if ctype == "sequence_arrange":
            return ChallengeValidator._validate_sequence(rules, payload)
        return ValidationOutcome(False, "unsupported_type", f"Unknown challenge type '{ctype}'.")

    @staticmethod
    def _validate_topology(rules: dict[str, Any], payload: dict[str, Any]) -> ValidationOutcome:
        expected_edges = _normalize_edges(rules.get("expected_edges", []))
        submitted_edges = _normalize_edges(payload.get("edges", []))
        if submitted_edges != expected_edges:
            missing = len(set(expected_edges) - set(submitted_edges))
            extra = len(set(submitted_edges) - set(expected_edges))
            return ValidationOutcome(
                False,
                "invalid_solution",
                f"Topology mismatch: {missing} required link(s) missing, {extra} invalid link(s) active.",
            )
        expected_assignments = rules.get("expected_assignments") or {}
        if expected_assignments:
            submitted_map = payload.get("assignments") or {}
            if not isinstance(submitted_map, dict):
                return ValidationOutcome(False, "invalid_payload", "Assignments must be a map.")
            for node_id, expected_val in expected_assignments.items():
                if str(submitted_map.get(node_id, "")).strip() != str(expected_val).strip():
                    return ValidationOutcome(
                        False,
                        "invalid_solution",
                        f"Node {node_id} configuration does not match target specification.",
                    )
        return ValidationOutcome(True, "solved", "Topology and node configuration verified.")

    @staticmethod
    def _validate_evidence(rules: dict[str, Any], payload: dict[str, Any]) -> ValidationOutcome:
        expected_items = sorted(str(x).strip() for x in rules.get("expected_selected", []))
        submitted_items = payload.get("selected_ids", [])
        if not isinstance(submitted_items, list):
            return ValidationOutcome(False, "invalid_payload", "selected_ids must be a list.")
        norm_sub = sorted({str(x).strip() for x in submitted_items if str(x).strip()})
        if norm_sub != expected_items:
            return ValidationOutcome(
                False,
                "invalid_solution",
                f"Selected {len(norm_sub)} evidence item(s); verify all critical evidence flags.",
            )
        expected_action = str(rules.get("expected_action", "")).strip()
        if expected_action:
            submitted_action = str(payload.get("action_id", "")).strip()
            if submitted_action != expected_action:
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    "Selected evidence matches, but the remediation/classification action is incorrect.",
                )
        return ValidationOutcome(
            True, "solved", "Evidence correlation and response action verified."
        )

    @staticmethod
    def _validate_code_repair(rules: dict[str, Any], payload: dict[str, Any]) -> ValidationOutcome:
        mode = str(rules.get("repair_mode", "fix_and_output"))
        if mode == "reorder_lines":
            expected_order = [str(x) for x in rules.get("expected_order", [])]
            submitted_order = [str(x) for x in (payload.get("line_order") or [])]
            if submitted_order != expected_order:
                right_pos = sum(
                    1 for a, b in zip(submitted_order, expected_order, strict=False) if a == b
                )
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    f"Code execution order incorrect ({right_pos}/{len(expected_order)} lines aligned).",
                )
            return ValidationOutcome(
                True, "solved", "Code sequence passes static control-flow validation."
            )

        if mode == "predict_output":
            expected_out = str(rules.get("expected_output", "")).strip()
            submitted_out = str(payload.get("output_text", "")).strip()
            if submitted_out != expected_out:
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    "Predicted output does not match the program's execution trace.",
                )
            if rules.get("expected_bug_line") is not None:
                try:
                    sub_line = int(payload.get("bug_line", -1))
                except (TypeError, ValueError):
                    return ValidationOutcome(
                        False, "invalid_payload", "bug_line must be an integer."
                    )
                if sub_line != int(rules["expected_bug_line"]):
                    return ValidationOutcome(
                        False,
                        "invalid_solution",
                        "Output matches, but inspect which line triggers the edge defect.",
                    )
            return ValidationOutcome(True, "solved", "Output prediction and defect trace verified.")

        # Default: fix_and_output / select_patch
        expected_line = rules.get("expected_bug_line")
        if expected_line is not None:
            try:
                sub_line = int(payload.get("bug_line", -1))
            except (TypeError, ValueError):
                return ValidationOutcome(False, "invalid_payload", "bug_line must be an integer.")
            if sub_line != int(expected_line):
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    "Target line is not the defective statement.",
                )
        expected_fix = str(rules.get("expected_fix_id", "")).strip()
        if expected_fix:
            sub_fix = str(payload.get("fix_id", "")).strip()
            if sub_fix != expected_fix:
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    "Buggy line located, but the selected patch breaks expected program output.",
                )
        return ValidationOutcome(True, "solved", "Code patch verified safely against test cases.")

    @staticmethod
    def _validate_diagram(rules: dict[str, Any], payload: dict[str, Any]) -> ValidationOutcome:
        expected_map = {
            str(k).strip(): str(v).strip() for k, v in (rules.get("expected_mapping") or {}).items()
        }
        submitted = payload.get("mapping") or {}
        if not isinstance(submitted, dict):
            return ValidationOutcome(False, "invalid_payload", "mapping must be a dictionary.")
        matched = 0
        for slot_id, expected_label in expected_map.items():
            if str(submitted.get(slot_id, "")).strip() == expected_label:
                matched += 1
        if matched != len(expected_map):
            return ValidationOutcome(
                False,
                "invalid_solution",
                f"Diagram check: {matched}/{len(expected_map)} target slots matched correctly.",
            )
        return ValidationOutcome(True, "solved", "All schematic/diagram labels verified.")

    @staticmethod
    def _validate_sequence(rules: dict[str, Any], payload: dict[str, Any]) -> ValidationOutcome:
        expected_order = [str(x).strip() for x in rules.get("expected_order", [])]
        submitted = payload.get("order") or []
        if not isinstance(submitted, list):
            return ValidationOutcome(False, "invalid_payload", "order must be a list.")
        norm_sub = [str(x).strip() for x in submitted]
        if norm_sub != expected_order:
            aligned = sum(1 for a, b in zip(norm_sub, expected_order, strict=False) if a == b)
            return ValidationOutcome(
                False,
                "invalid_solution",
                f"Sequence alignment: {aligned}/{len(expected_order)} steps in correct position.",
            )
        expected_cipher = str(rules.get("expected_cipher", "")).strip().upper()
        if expected_cipher:
            sub_cipher = str(payload.get("cipher_text", "")).strip().upper()
            if sub_cipher != expected_cipher:
                return ValidationOutcome(
                    False,
                    "invalid_solution",
                    "Order is accurate, but the archive/routing cipher key is incorrect.",
                )
        return ValidationOutcome(True, "solved", "Sequence order and key verification passed.")
