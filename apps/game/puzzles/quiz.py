"""Asymmetric Education Expedition puzzle engine supporting 6 interactive round formats."""

import copy
import random
from typing import Any

from apps.game.education_rounds import FORMAT_LABELS, HALF_TRUTH_VERDICTS
from apps.game.puzzles import registry
from apps.game.puzzles.base import ActionContext, InvalidPayload, NotAllowed, Puzzle, RuleError


def _active_card(pstate: dict[str, Any]) -> dict[str, Any] | None:
    questions = pstate.get("secrets", {}).get("questions", [])
    idx = int(pstate.get("current_round", 0))
    if 0 <= idx < len(questions):
        return questions[idx]
    return None


def _card_format(card: dict[str, Any] | None) -> str:
    if not card:
        return "split_question"
    return str(card.get("format") or "split_question")


def _right_answer_display(card: dict[str, Any]) -> str:
    fmt = _card_format(card)
    if fmt == "split_question":
        ans = int(card.get("a", card.get("answer", 0)))
        opts = card.get("o") or card.get("agent", {}).get("options", [])
        return str(opts[ans]) if 0 <= ans < len(opts) else str(ans)
    if fmt == "half_truth":
        ans = int(card.get("a", card.get("answer", 0)))
        return HALF_TRUTH_VERDICTS[ans] if 0 <= ans < 4 else str(ans)
    if fmt == "decode_term":
        return str(card.get("answer", ""))
    if fmt == "odd_one_out":
        items = card.get("agent", {}).get("items", [])
        odd_ans = [int(i) for i in card.get("answer", [])]
        return ", ".join(str(items[i]) for i in odd_ans if 0 <= i < len(items))
    if fmt == "match_pairs":
        terms = card.get("analyst", {}).get("terms", [])
        defs = card.get("agent", {}).get("definitions", [])
        ans = card.get("answer", [])
        parts = []
        for d_i, t_i in enumerate(ans):
            t_lbl = terms[t_i] if 0 <= t_i < len(terms) else str(t_i)
            d_lbl = defs[d_i] if 0 <= d_i < len(defs) else str(d_i)
            parts.append(f"{t_lbl} = {d_lbl}")
        return "; ".join(parts)
    if fmt == "order_chain":
        steps = card.get("agent", {}).get("steps", [])
        ans = card.get("answer", [])
        return " -> ".join(str(steps[i]) for i in ans if 0 <= i < len(steps))
    return str(card.get("answer", ""))


def _submitted_summary(card: dict[str, Any], payload: dict[str, Any]) -> str:
    fmt = _card_format(card)
    if fmt in ("split_question", "half_truth"):
        choice = int(payload["choice"])
        opts = (
            HALF_TRUTH_VERDICTS
            if fmt == "half_truth"
            else (card.get("o") or card.get("agent", {}).get("options", []))
        )
        return str(opts[choice]) if 0 <= choice < len(opts) else str(choice)
    if fmt == "decode_term":
        return str(payload.get("text", "")).strip().upper()
    if fmt == "odd_one_out":
        items = card.get("agent", {}).get("items", [])
        chosen = sorted(int(i) for i in payload.get("choices", []))
        return ", ".join(str(items[i]) for i in chosen if 0 <= i < len(items))
    if fmt == "match_pairs":
        return f"Pairs {payload.get('pairs')}"
    if fmt == "order_chain":
        return f"Order {payload.get('order')}"
    return str(payload)


def _format_briefing_lines(fmt: str) -> dict[str, str]:
    lines = {
        "split_question": {
            "analyst": "Hold the question stem and topic glossary.",
            "hacker": "Unlock clue levels on the Decoder Bench.",
            "agent": "Select the matching answer plate and commit.",
        },
        "half_truth": {
            "analyst": "Read the FIRST half of the claim aloud.",
            "hacker": "Read the SECOND half and archive note aloud.",
            "agent": "Judge whether half 1, half 2, both, or neither is true.",
        },
        "decode_term": {
            "analyst": "Hold the definition and exact letter count.",
            "hacker": "Hold the Caesar cipher text and numeric shift key.",
            "agent": "Decode the secret term and enter it on the keypad.",
        },
        "odd_one_out": {
            "analyst": "Read the strict category rule aloud.",
            "hacker": "Inspect sensor flags (one may be noise!).",
            "agent": "Spot and select the 2 items that break the rule.",
        },
        "match_pairs": {
            "analyst": "Hold the 4 concept terms.",
            "hacker": "Hold anchor hints linking 2 of the 4 pairs.",
            "agent": "Connect every definition to its matching term.",
        },
        "order_chain": {
            "analyst": "Read the process rule aloud.",
            "hacker": "Hold which step goes FIRST and which goes LAST.",
            "agent": "Arrange the 4 scrambled steps into exact sequence.",
        },
    }
    return lines.get(fmt, lines["split_question"])


class QuizPuzzle(Puzzle):
    """Multi-format Expedition Gate puzzle module enabled in Education Mode."""

    key = "quiz"
    roles = ("analyst", "hacker", "agent", "coordinator")
    actions = {
        "answer_quiz": ("agent",),
        "round_submit": ("agent",),
        "round_interact": ("analyst", "hacker", "agent", "coordinator"),
    }

    def is_enabled_for_mode(self, mode: str) -> bool:
        """Quiz/Expedition is attached conditionally by `generate_initial_state`."""
        return False

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        """Unused for Classic state generation; Education uses `education_bank.build_quiz_pstate`."""
        return {}

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        """Return strictly role-isolated round projection across all 6 Expedition formats."""
        questions = pstate.get("secrets", {}).get("questions", [])
        idx = int(pstate.get("current_round", 0))
        total = int(pstate.get("rounds", len(questions)))
        active_q = questions[idx] if 0 <= idx < len(questions) else None
        fmt = _card_format(active_q)

        out: dict[str, Any] = {
            "status": pstate.get("status", "pending"),
            "topic": pstate.get("topic", ""),
            "rounds": total,
            "current_round": idx,
            "correct_count": int(pstate.get("correct_count", 0)),
            "format": fmt,
            "format_label": FORMAT_LABELS.get(fmt, "Split Question"),
            "is_final_gate": bool(active_q.get("is_final_gate")) if active_q else False,
            "beat": str(pstate.get("beat", "play")),
            "briefing_role_line": _format_briefing_lines(fmt).get(role, ""),
            "atlas": copy.deepcopy(pstate.get("atlas", {})),
            "relaxed": bool(pstate.get("relaxed", False)),
            "sync_streak": int(pstate.get("sync_streak", 0)),
            "sync_bonus_available": bool(pstate.get("sync_bonus_available", False)),
            "knowledge_score": int(pstate.get("knowledge_score", 0)),
            "double_down_round": bool(pstate.get("double_down_round", False)),
            "strong_hints_used": int(pstate.get("strong_hints_used", 0)),
            "last_reveal": copy.deepcopy(pstate.get("last_reveal")),
            "concept_cards": copy.deepcopy(pstate.get("concept_cards", [])),
            "history": copy.deepcopy(pstate.get("history", [])),
        }

        if role == "analyst":
            if active_q:
                out["analyst_data"] = copy.deepcopy(active_q.get("analyst", {}))
                if fmt == "split_question":
                    out["question"] = active_q.get("q") or active_q.get("analyst", {}).get(
                        "question"
                    )
                elif fmt == "half_truth":
                    out["question"] = active_q["analyst"]["claim_1"]
                elif fmt == "decode_term":
                    out["question"] = active_q["analyst"]["definition"]
                elif fmt == "odd_one_out":
                    out["question"] = active_q["analyst"]["rule"]
                elif fmt == "order_chain":
                    out["question"] = active_q["analyst"]["process_rule"]
                else:
                    out["question"] = None
            else:
                out["analyst_data"] = {}
                out["question"] = None
        elif role == "hacker":
            unlocked = list(pstate.get("unlocked_hints_round", []))
            out["unlocked_hints"] = unlocked
            out["hint_level"] = int(pstate.get("hint_level_round", 0))
            out["hint_used"] = bool(pstate.get("hint_used_round", False))
            out["clue"] = unlocked[-1] if unlocked else None
            if active_q and fmt != "split_question":
                out["hacker_data"] = copy.deepcopy(active_q.get("hacker", {}))
            else:
                out["hacker_data"] = {}
        elif role == "agent":
            out["eliminated_options"] = list(pstate.get("eliminated_options", []))
            out["locked_pairs"] = dict(pstate.get("locked_pairs", {}))
            out["pair_tries_left"] = int(pstate.get("pair_tries_left", 3))
            out["chain_right_count"] = pstate.get("chain_right_count")
            if active_q:
                agent_sec = copy.deepcopy(active_q.get("agent", {}))
                if fmt in ("split_question", "half_truth"):
                    opts = (
                        list(HALF_TRUTH_VERDICTS)
                        if fmt == "half_truth"
                        else list(active_q.get("o") or agent_sec.get("options", []))
                    )
                    out["options"] = opts
                    agent_sec["options"] = opts
                else:
                    out["options"] = []
                out["agent_data"] = agent_sec
            else:
                out["options"] = []
                out["agent_data"] = {}
        elif role == "judge" and active_q:
            out["analyst_data"] = copy.deepcopy(active_q.get("analyst", {}))
            out["hacker_data"] = copy.deepcopy(active_q.get("hacker", {}))
            out["agent_data"] = copy.deepcopy(active_q.get("agent", {}))
            out["question"] = active_q.get("q")
            out["clue"] = active_q.get("c")
            out["options"] = list(active_q.get("o", []))
            out["answer"] = copy.deepcopy(active_q.get("answer", active_q.get("a")))
            if "a" in active_q:
                out["answer_index"] = active_q["a"]
        return out

    def validate_payload(
        self,
        action: str,
        payload: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> None:
        """Validate `answer_quiz`, `round_submit`, and `round_interact` schemas."""
        if action not in ("answer_quiz", "round_submit", "round_interact"):
            raise InvalidPayload(f"Unsupported action '{action}' for quiz.")

        if action == "round_interact":
            kind = payload.get("kind")
            if kind not in (
                "ready_beat",
                "dismiss_reveal",
                "double_down",
                "link_pair",
                "check_order",
            ):
                raise InvalidPayload("Invalid round_interact kind.")
            if kind == "link_pair":
                d_idx = payload.get("def_idx")
                t_idx = payload.get("term_idx")
                if (
                    isinstance(d_idx, bool)
                    or isinstance(t_idx, bool)
                    or not isinstance(d_idx, int)
                    or not isinstance(t_idx, int)
                    or not (0 <= d_idx < 4)
                    or not (0 <= t_idx < 4)
                ):
                    raise InvalidPayload("'def_idx' and 'term_idx' must be integers 0..3.")
            elif kind == "check_order":
                order = payload.get("order")
                if (
                    not isinstance(order, list)
                    or len(order) != 4
                    or sorted(
                        int(x) for x in order if isinstance(x, int) and not isinstance(x, bool)
                    )
                    != [0, 1, 2, 3]
                ):
                    raise InvalidPayload("'order' must be a permutation of [0, 1, 2, 3].")
            return

        if action == "answer_quiz":
            choice = payload.get("choice")
            if isinstance(choice, bool) or not isinstance(choice, int) or not (0 <= choice <= 3):
                raise InvalidPayload("'choice' must be an integer between 0 and 3.")
            return

        # `round_submit`: shape verified cleanly at apply-time against the active card format,
        # while catching obvious bad types upfront.
        if not isinstance(payload, dict) or not payload:
            raise InvalidPayload("Submission payload cannot be empty.")

    def _validate_format_submission(self, fmt: str, payload: dict[str, Any]) -> None:
        if fmt in ("split_question", "half_truth"):
            choice = payload.get("choice")
            if isinstance(choice, bool) or not isinstance(choice, int) or not (0 <= choice <= 3):
                raise InvalidPayload("'choice' must be an integer between 0 and 3.")
        elif fmt == "decode_term":
            text = payload.get("text")
            if not isinstance(text, str) or not (1 <= len(text.strip()) <= 30):
                raise InvalidPayload("'text' must be a non-empty decoded term string.")
        elif fmt == "odd_one_out":
            choices = payload.get("choices")
            if (
                not isinstance(choices, list)
                or len(choices) != 2
                or any(
                    isinstance(c, bool) or not isinstance(c, int) or not (0 <= c < 6)
                    for c in choices
                )
                or choices[0] == choices[1]
            ):
                raise InvalidPayload("'choices' must contain 2 distinct item indices 0..5.")
        elif fmt == "match_pairs":
            pairs = payload.get("pairs")
            if (
                not isinstance(pairs, list)
                or len(pairs) != 4
                or sorted(int(x) for x in pairs if isinstance(x, int) and not isinstance(x, bool))
                != [0, 1, 2, 3]
            ):
                raise InvalidPayload("'pairs' must map all 4 definitions to distinct terms 0..3.")
        elif fmt == "order_chain":
            order = payload.get("order")
            if (
                not isinstance(order, list)
                or len(order) != 4
                or sorted(int(x) for x in order if isinstance(x, int) and not isinstance(x, bool))
                != [0, 1, 2, 3]
            ):
                raise InvalidPayload("'order' must be a permutation of [0, 1, 2, 3].")

    def _is_submission_correct(
        self,
        card: dict[str, Any],
        payload: dict[str, Any],
        eliminated: list[int],
    ) -> bool:
        fmt = _card_format(card)
        if fmt in ("split_question", "half_truth"):
            choice = int(payload["choice"])
            if choice in eliminated:
                raise InvalidPayload("That option is no longer available.")
            expected = int(card.get("a", card.get("answer", 0)))
            return choice == expected
        if fmt == "decode_term":
            submitted = str(payload["text"]).strip().upper()
            expected_str = str(card["answer"]).strip().upper()
            return submitted == expected_str
        if fmt == "odd_one_out":
            chosen = sorted(int(i) for i in payload["choices"])
            if any(c in eliminated for c in chosen):
                raise InvalidPayload("One of those eliminated items is disabled.")
            expected_pair = sorted(int(i) for i in card["answer"])
            return chosen == expected_pair
        if fmt == "match_pairs":
            pairs = [int(i) for i in payload["pairs"]]
            return pairs == [int(i) for i in card["answer"]]
        if fmt == "order_chain":
            order = [int(i) for i in payload["order"]]
            return order == [int(i) for i in card["answer"]]
        return False

    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx: ActionContext | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Evaluate round interactions or final submissions across all 6 formats."""
        if pstate.get("status") == "solved":
            raise NotAllowed("Expedition is already complete.")

        new_state = copy.deepcopy(pstate)
        questions = new_state.get("secrets", {}).get("questions", [])
        idx = int(new_state.get("current_round", 0))
        if idx < 0 or idx >= len(questions):
            raise NotAllowed("No active Gate remaining.")

        card = questions[idx]
        fmt = _card_format(card)
        total = len(questions)
        difficulty = ctx.difficulty if ctx is not None else "normal"

        if action == "round_interact":
            kind = str(payload["kind"])
            if kind == "ready_beat":
                new_state["beat"] = "play"
                return new_state, {"result": "beat_ready", "beat": "play"}
            if kind == "dismiss_reveal":
                new_state["last_reveal"] = None
                return new_state, {"result": "reveal_dismissed"}
            if kind == "double_down":
                if role != "agent":
                    raise RuleError("Only Gate Console can engage Double Down.", code="not_allowed")
                new_state["double_down_round"] = not bool(new_state.get("double_down_round", False))
                return new_state, {
                    "result": "double_down_toggled",
                    "double_down": new_state["double_down_round"],
                }
            if kind == "link_pair":
                if role != "agent" or fmt != "match_pairs":
                    raise RuleError(
                        "Pair linking is only active on Match Pairs.", code="interact_invalid"
                    )
                d_idx = str(int(payload["def_idx"]))
                t_idx = int(payload["term_idx"])
                if d_idx in new_state.get("locked_pairs", {}):
                    raise RuleError("That pair is already locked.", code="step_locked")
                if int(new_state.get("pair_tries_left", 3)) <= 0:
                    raise RuleError("Pair tries exhausted for this gate.", code="tries_exhausted")
                correct_term = int(card["answer"][int(d_idx)])
                if t_idx == correct_term:
                    locked = dict(new_state.get("locked_pairs", {}))
                    locked[d_idx] = t_idx
                    new_state["locked_pairs"] = locked
                    all_locked = len(locked) == 4
                    return new_state, {
                        "result": "pair_locked",
                        "def_idx": int(d_idx),
                        "term_idx": t_idx,
                        "locked_count": len(locked),
                        "all_locked": all_locked,
                    }
                new_state["pair_tries_left"] = max(0, int(new_state.get("pair_tries_left", 3)) - 1)
                return new_state, {
                    "result": "pair_wrong",
                    "penalty_s": 0 if new_state.get("relaxed") else 5,
                    "tries_left": new_state["pair_tries_left"],
                }
            if kind == "check_order":
                if role != "agent" or fmt != "order_chain":
                    raise RuleError(
                        "Order checking is only active on Order the Chain.", code="interact_invalid"
                    )
                submitted = [int(i) for i in payload["order"]]
                expected = [int(i) for i in card["answer"]]
                right_count = sum(1 for a, b in zip(submitted, expected, strict=True) if a == b)
                new_state["chain_right_count"] = right_count
                return new_state, {
                    "result": "order_checked",
                    "right_count": right_count,
                    "total_steps": 4,
                }

        # Final submission (`answer_quiz` or `round_submit`)
        new_state["beat"] = "play"
        self._validate_format_submission(fmt, payload)
        eliminated = list(new_state.get("eliminated_options", []))
        is_correct = self._is_submission_correct(card, payload, eliminated)

        if is_correct:
            new_state["correct_count"] = int(new_state.get("correct_count", 0)) + 1
            new_state["sync_streak"] = int(new_state.get("sync_streak", 0)) + 1
            if new_state["sync_streak"] >= 3:
                new_state["sync_bonus_available"] = True

            is_final = bool(card.get("is_final_gate")) or idx == total - 1
            is_dd = bool(new_state.get("double_down_round", False))
            pts = 200 if (is_dd or is_final) else 100
            new_state["knowledge_score"] = int(new_state.get("knowledge_score", 0)) + pts

            right_ans = _right_answer_display(card)
            recap = str(card.get("recap") or card.get("exp") or "")
            concept_meta = dict(
                card.get("concept") or {"title": card.get("topic", "Gate"), "one_line": recap}
            )
            strong_used = int(new_state.get("hint_level_round", 0)) >= 3

            reveal_obj = {
                "round": idx + 1,
                "format": fmt,
                "format_label": FORMAT_LABELS.get(fmt, "Gate"),
                "title": concept_meta.get("title", f"Gate {idx + 1}"),
                "correct": True,
                "right_answer": right_ans,
                "recap": recap,
                "concept": concept_meta,
                "points": pts,
                "double_down": is_dd,
                "strong_hint_used": strong_used,
            }
            new_state["last_reveal"] = reveal_obj
            new_state.setdefault("concept_cards", []).append(
                {
                    "round": idx + 1,
                    "format": fmt,
                    "title": concept_meta.get("title", f"Gate {idx + 1}"),
                    "one_line": concept_meta.get("one_line", recap),
                    "illustration": concept_meta.get("illustration", "custom"),
                    "collected": True,
                    "right_answer": right_ans,
                    "recap": recap,
                    "points": pts,
                    "strong_hint_used": strong_used,
                }
            )
            new_state.setdefault("history", []).append(
                {
                    "round": idx + 1,
                    "format": fmt,
                    "format_label": FORMAT_LABELS.get(fmt, "Gate"),
                    "q": str(card.get("q") or concept_meta.get("title") or f"Gate {idx + 1}"),
                    "chosen": _submitted_summary(card, payload),
                    "right_answer": right_ans,
                    "correct": True,
                    "exp": recap,
                    "points": pts,
                    "strong_hint_used": strong_used,
                }
            )

            # Advance to next Gate and reset per-round state
            new_state["current_round"] = idx + 1
            new_state["wrong_in_round"] = 0
            new_state["eliminated_options"] = []
            new_state["locked_pairs"] = {}
            new_state["pair_tries_left"] = 3
            new_state["chain_right_count"] = None
            new_state["hint_used_round"] = False
            new_state["hint_level_round"] = 0
            new_state["unlocked_hints_round"] = []
            new_state["review_used_round"] = False
            new_state["double_down_round"] = False
            new_state["beat"] = "briefing" if new_state["current_round"] < total else "finished"
            if new_state["current_round"] >= total:
                new_state["status"] = "solved"
            return new_state, {
                "result": "correct",
                "round": idx + 1,
                "total_rounds": total,
                "format": fmt,
                "solved": new_state["status"] == "solved",
                "exp": recap,
                "points": pts,
                "knowledge_score": new_state["knowledge_score"],
                "sync_streak": new_state["sync_streak"],
                "sync_bonus_available": new_state["sync_bonus_available"],
            }

        # Wrong submission handling
        new_state["sync_streak"] = 0
        if fmt in ("split_question", "half_truth") and "choice" in payload:
            choice = int(payload["choice"])
            if choice not in eliminated:
                eliminated.append(choice)
            new_state["eliminated_options"] = eliminated
        elif fmt == "order_chain" and "order" in payload:
            submitted = [int(i) for i in payload["order"]]
            expected = [int(i) for i in card["answer"]]
            new_state["chain_right_count"] = sum(
                1 for a, b in zip(submitted, expected, strict=True) if a == b
            )

        wrong_count = int(new_state.get("wrong_in_round", 0))
        new_state["wrong_in_round"] = wrong_count + 1
        new_state.setdefault("history", []).append(
            {
                "round": idx + 1,
                "format": fmt,
                "format_label": FORMAT_LABELS.get(fmt, "Gate"),
                "q": str(
                    card.get("q") or card.get("concept", {}).get("title") or f"Gate {idx + 1}"
                ),
                "chosen": _submitted_summary(card, payload),
                "correct": False,
                "points": 0,
            }
        )
        is_dd = bool(new_state.get("double_down_round", False))
        if difficulty == "easy" and wrong_count == 0 and not is_dd:
            return new_state, {
                "result": "retry",
                "round": idx + 1,
                "total_rounds": total,
                "format": fmt,
                "solved": False,
                "chain_right_count": new_state.get("chain_right_count"),
                "message": "Not quite - try again",
            }
        return new_state, {
            "result": "wrong",
            "round": idx + 1,
            "total_rounds": total,
            "format": fmt,
            "solved": False,
            "chain_right_count": new_state.get("chain_right_count"),
        }

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        """Return True when all Expedition Gates are complete."""
        return pstate.get("status") == "solved"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        """Return the reference answer sequence for all remaining Gates."""
        questions = pstate.get("secrets", {}).get("questions", [])
        start = int(pstate.get("current_round", 0))
        actions: list[dict[str, Any]] = []
        for card in questions[start:]:
            fmt = _card_format(card)
            if fmt in ("split_question", "half_truth"):
                actions.append(
                    {
                        "role": "agent",
                        "action": "round_submit",
                        "payload": {"choice": int(card.get("a", card.get("answer", 0)))},
                    }
                )
            elif fmt == "decode_term":
                actions.append(
                    {
                        "role": "agent",
                        "action": "round_submit",
                        "payload": {"text": str(card["answer"])},
                    }
                )
            elif fmt == "odd_one_out":
                actions.append(
                    {
                        "role": "agent",
                        "action": "round_submit",
                        "payload": {"choices": list(card["answer"])},
                    }
                )
            elif fmt == "match_pairs":
                actions.append(
                    {
                        "role": "agent",
                        "action": "round_submit",
                        "payload": {"pairs": list(card["answer"])},
                    }
                )
            elif fmt == "order_chain":
                actions.append(
                    {
                        "role": "agent",
                        "action": "round_submit",
                        "payload": {"order": list(card["answer"])},
                    }
                )
        return actions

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
        """Return canonical answer tuple across formats."""
        questions = pstate.get("secrets", {}).get("questions", [])
        out = []
        for i, card in enumerate(questions):
            ans = card.get("a", card.get("answer"))
            if isinstance(ans, list):
                ans = tuple(ans)
            out.append((i, ans))
        return frozenset(out)


registry.register(QuizPuzzle())
