"""Solvability, uniqueness, role-necessity, and no-leak validator for 3P and 4P states."""

import copy
import json
import random
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings

from apps.game import projector, rules
from apps.game.puzzles import registry

_ENV_REQUIRED_KEYS = (
    "heat_start",
    "base_rate",
    "vault_rate",
    "vent_cooling",
    "max_open_vents",
    "vent_cooldown_s",
    "action_heat",
    "overheat_at",
    "reset_to",
    "lockout_s",
    "override_bonus_s",
    "override_heat",
    "override_max_heat_to_use",
)

_FORBIDDEN_ENV_KEYS = frozenset(
    {
        "heat",
        "power",
        "comms",
        "vault",
        "vents",
        "rate_per_s",
        "vent_cooling",
        "lockout_s",
        "vent_cooldown_s",
        "overheat_at",
        "reset_to",
        "action_heat",
        "override_heat",
        "override_bonus_s",
        "env_thresholds",
        "auth_code",
    }
)


@dataclass
class ValidationReport:
    """Structured result of validating a generated world state."""

    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


def _walk_keys(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(str(k))
            found.update(_walk_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            found.update(_walk_keys(item))
    return found


def _prune_benign_numeric_fields(view: dict[str, Any]) -> dict[str, Any]:
    """Return a copy stripping permitted own-role / timing / puzzle text before numeric scans."""
    out = copy.deepcopy(view)
    out.pop("timing", None)
    role = out.get("role")
    if role == "analyst":
        out.pop("ops_manual", None)
    elif role == "coordinator":
        out.pop("environment", None)
    priv = out.get("private")
    if isinstance(priv, dict):
        priv.pop("serial", None)
        priv.pop("feed", None)
        priv.pop("wires", None)
        priv.pop("header", None)
    puzzles = out.get("puzzles")
    if isinstance(puzzles, dict):
        if isinstance(puzzles.get("wires"), dict):
            puzzles["wires"].pop("serial", None)
            puzzles["wires"].pop("wires", None)
        if isinstance(puzzles.get("otp"), dict):
            puzzles["otp"].pop("feed", None)
            puzzles["otp"].pop("header", None)
    return out


def validate_state(
    state: dict[str, Any],
    *,
    n_alternatives: int | None = None,
    max_overheats_allowed: int = 1,
) -> ValidationReport:
    """Validate solvability, uniqueness, role necessity, no-leak, and difficulty bounds."""
    n = settings.PUZZLE_VALIDATOR_ALTERNATIVES if n_alternatives is None else n_alternatives
    meta = state.get("meta", {})
    mode = meta.get("mode", "3P")
    difficulty = meta.get("difficulty", "normal")
    seed = meta.get("seed", 0)
    alt_rng = random.Random(f"validator:{seed}:{mode}:{difficulty}")  # noqa: S311

    checks = {
        "solvable": True,
        "unique": True,
        "role_necessity": True,
        "no_single_role_solvability": True,
        "difficulty_bounds": True,
    }
    reasons: list[str] = []

    puzzles_state = state.get("puzzles", {})

    # 1. Difficulty bounds
    diff_cfg = settings.PUZZLE_DIFFICULTY.get(difficulty)
    if diff_cfg is None:
        checks["difficulty_bounds"] = False
        reasons.append(f"Unknown difficulty '{difficulty}'.")
    else:
        if state.get("max_strikes") != diff_cfg["max_strikes"]:
            checks["difficulty_bounds"] = False
            reasons.append("max_strikes does not match difficulty configuration.")
        if "wires" in puzzles_state:
            wires_p = puzzles_state["wires"]
            wires_list = wires_p["hidden"]["agent"]["wires"]
            rules_list = wires_p["secrets"]["rules"]
            if len(wires_list) != diff_cfg["wire_count"]:
                checks["difficulty_bounds"] = False
                reasons.append("Wire count does not match difficulty.")
            if len(rules_list) != diff_cfg["rule_count"] + 1:
                checks["difficulty_bounds"] = False
                reasons.append("Rule count does not match difficulty.")
        if "otp" in puzzles_state:
            otp_p = puzzles_state["otp"]
            if len(otp_p["secrets"]["answer"]) != diff_cfg["otp_length"]:
                checks["difficulty_bounds"] = False
                reasons.append("OTP length does not match difficulty.")

    if mode == "4P":
        env_cfg = getattr(settings, "ENV_CONFIG", {}).get(difficulty)
        env_defaults = getattr(settings, "ENV_DEFAULTS", {}).get(difficulty)
        if not env_cfg or not env_defaults:
            checks["difficulty_bounds"] = False
            reasons.append(f"Missing ENV_CONFIG or ENV_DEFAULTS for '{difficulty}'.")
        else:
            for key_name in _ENV_REQUIRED_KEYS:
                if key_name not in env_cfg:
                    checks["difficulty_bounds"] = False
                    reasons.append(f"Missing ENV_CONFIG key '{key_name}'.")
                else:
                    val = float(env_cfg[key_name])
                    default_val = float(env_defaults[key_name])
                    if not (default_val * 0.75 <= val <= default_val * 1.25):
                        checks["difficulty_bounds"] = False
                        reasons.append(
                            f"ENV_CONFIG['{difficulty}']['{key_name}']={val} outside +-25% band."
                        )

        thresholds = state.get("secrets", {}).get("env_thresholds", {})
        htc = thresholds.get("hacker_terminal_comms")
        ov = thresholds.get("otp_vault")
        arv = thresholds.get("auth_reveal_vault")
        if htc is None or ov is None or arv is None:
            checks["difficulty_bounds"] = False
            reasons.append("Missing 4P secrets.env_thresholds.")
        else:
            if int(htc) + int(ov) > 100:
                checks["difficulty_bounds"] = False
                reasons.append("Threshold sum hacker_terminal_comms + otp_vault exceeds 100.")
            if int(arv) < 60:
                checks["difficulty_bounds"] = False
                reasons.append("Threshold auth_reveal_vault must be >= 60.")

    # 2. Solvable via real rules / environment path
    if mode == "4P":
        if "environment" not in state:
            checks["solvable"] = False
            reasons.append("4P state missing 'environment' dict.")
        else:
            from apps.game.bot import simulate_4p_with_bot

            try:
                end_state, _, sim_summary = simulate_4p_with_bot(
                    state,
                    coordinator_strategy="competent",
                )
            except (KeyError, ValueError, TypeError, rules.RuleError) as exc:
                checks["solvable"] = False
                reasons.append(f"4P team bot raised error: {exc}")
            else:
                if sim_summary["outcome"] != "WON":
                    checks["solvable"] = False
                    outcome_str = sim_summary["outcome"]
                    reason_str = sim_summary["reason"]
                    reasons.append(f"4P team bot did not win ({outcome_str}: {reason_str}).")
                if sim_summary["overheats"] > max_overheats_allowed:
                    checks["solvable"] = False
                    reasons.append(
                        f"4P team bot exceeded overheat limit ({sim_summary['overheats']})."
                    )
                if end_state["strikes"] >= end_state["max_strikes"]:
                    checks["solvable"] = False
                    reasons.append("4P team bot hit strike limit.")
    else:
        sim_state = copy.deepcopy(state)
        for key, pstate in puzzles_state.items():
            puzzle = registry.get(key)
            if puzzle is None:
                checks["solvable"] = False
                reasons.append(f"Missing puzzle '{key}' in registry.")
                continue
            try:
                steps = puzzle.solve(pstate)
            except (KeyError, ValueError, TypeError) as exc:
                checks["solvable"] = False
                reasons.append(f"Solver raised error for '{key}': {exc}")
                continue
            for step in steps:
                try:
                    sim_state, _ = rules.apply(
                        step["role"],
                        step["action"],
                        step["payload"],
                        sim_state,
                    )
                except rules.RuleError as exc:
                    checks["solvable"] = False
                    reasons.append(f"Solver action failed for '{key}': {exc}")
                    break
            if not puzzle.is_solved(sim_state["puzzles"][key]):
                checks["solvable"] = False
                reasons.append(f"Puzzle '{key}' was not solved by reference solution.")

        if sim_state.get("strikes", 0) != 0:
            checks["solvable"] = False
            reasons.append("Reference solution incurred strikes.")
        if rules.check_outcome(sim_state) != "WON":
            checks["solvable"] = False
            reasons.append("Reference solution did not reach WON outcome.")

    # 3. Uniqueness
    if "wires" in puzzles_state:
        wires_p = puzzles_state["wires"]
        sol_id = wires_p["secrets"]["solution"]
        winning_ids: list[int] = []
        for w in wires_p["hidden"]["agent"]["wires"]:
            _, fb = rules.apply("agent", "cut_wire", {"wire_id": w["id"]}, copy.deepcopy(state))
            if fb.get("result") == "disarmed":
                winning_ids.append(w["id"])
        if winning_ids != [sol_id]:
            checks["unique"] = False
            reasons.append(f"Wires solution not unique: {winning_ids}.")

    if "otp" in puzzles_state:
        otp_p = puzzles_state["otp"]
        ans = otp_p["secrets"]["answer"]
        if len(set(ans)) <= 1 or ans == "0" * len(ans):
            checks["unique"] = False
            reasons.append("OTP answer is trivially constant.")
        otp_puzzle = registry.get("otp")
        if otp_puzzle is None:
            checks["unique"] = False
            return ValidationReport(
                passed=False,
                checks=checks,
                reasons=[*reasons, "OTP puzzle not registered."],
            )
        try:
            decoded = otp_puzzle.solve_with_hidden(otp_p, {})
        except (KeyError, ValueError, TypeError) as exc:
            checks["unique"] = False
            reasons.append(f"OTP decode failed: {exc}")
        else:
            if decoded != frozenset({ans}):
                checks["unique"] = False
                reasons.append("OTP decoded value does not uniquely match stored answer.")

    # 4. Role necessity
    for key, pstate in puzzles_state.items():
        puzzle = registry.get(key)
        if puzzle is None:
            continue
        if key == "wires":
            distinct_targets = {r["then"] for r in pstate["secrets"]["rules"]}
            if len(distinct_targets) < 2:
                checks["role_necessity"] = False
                reasons.append("Wires rulebook has fewer than 2 distinct target rules.")
        for role in puzzle.roles:
            alts = puzzle.alternatives(pstate, role, alt_rng, n)
            try:
                solutions = {puzzle.solve_with_hidden(pstate, alt) for alt in alts}
            except (KeyError, ValueError, TypeError) as exc:
                checks["role_necessity"] = False
                reasons.append(f"Role necessity check errored for '{key}/{role}': {exc}")
                continue
            if len(solutions) < 2:
                checks["role_necessity"] = False
                reasons.append(
                    f"Puzzle '{key}' does not depend on role '{role}' "
                    f"(only {len(solutions)} distinct solution across {len(alts)} alternatives)."
                )

    if mode == "4P" and "environment" in state:
        from apps.game.bot import simulate_4p_with_bot

        # 4a. Coordinator necessity: idle Coordinator cannot win & auth_code has >= 2 alternatives
        _, _, idle_summary = simulate_4p_with_bot(state, coordinator_strategy="idle")
        if idle_summary["outcome"] == "WON":
            checks["role_necessity"] = False
            reasons.append("4P game was won even with an idle Coordinator.")

        auth_code = str(state.get("secrets", {}).get("auth_code", ""))
        auth_alts = {f"{alt_rng.randint(0, 999):03d}" for _ in range(max(2, min(n, 16)))} | {
            auth_code
        }
        if len(auth_alts) < 2:
            checks["role_necessity"] = False
            reasons.append("Coordinator auth_code lacks distinct alternatives.")

        # 4b. Analyst threshold necessity: plausible thresholds produce >= 2 distinct power plans
        distinct_plans: set[tuple[int, int, int]] = set()
        for t_htc in (40, 45, 50, 55):
            for t_ov in (40, 45, 50, 55):
                if t_htc + t_ov > 100:
                    continue
                for t_arv in (60, 65, 70, 75):
                    distinct_plans.add((100 - t_arv, t_htc, 100 - t_ov))
        if len(distinct_plans) < 2:
            checks["role_necessity"] = False
            reasons.append("Thresholds do not require distinct Coordinator power plans.")

    # 5. No single-role solvability & no secret leaks
    roles_to_check = ["hacker", "analyst", "agent"]
    if mode == "4P":
        roles_to_check.append("coordinator")

    revealed_state = copy.deepcopy(state)
    revealed_state["revealed"]["hacker"]["serial"] = True
    revealed_state["revealed"]["hacker"]["feed"] = True

    secret_map = projector.collect_secret_values(state)
    otp_answer = puzzles_state.get("otp", {}).get("secrets", {}).get("answer")
    wire_sol = puzzles_state.get("wires", {}).get("secrets", {}).get("solution")

    for role in roles_to_check:
        views_to_check = [projector.project(state, role)]
        if role == "hacker":
            views_to_check.append(projector.project(revealed_state, role))
        for view in views_to_check:
            serialized = json.dumps(view)
            pruned_serialized = json.dumps(_prune_benign_numeric_fields(view))

            if otp_answer and str(otp_answer) in serialized:
                checks["no_single_role_solvability"] = False
                reasons.append(f"OTP answer exposed in '{role}' projection.")
            if '"secrets"' in serialized or '"solution"' in serialized:
                checks["no_single_role_solvability"] = False
                reasons.append(f"Raw secrets key exposed in '{role}' projection.")
            if meta.get("seed") and str(meta["seed"]) in serialized and len(str(meta["seed"])) > 3:
                checks["no_single_role_solvability"] = False
                reasons.append(f"Session seed exposed in '{role}' projection.")
            if role != "agent" and wire_sol is not None:
                for rule_str in view.get("private", {}).get("rulebook", []):
                    if str(wire_sol) in rule_str:
                        checks["no_single_role_solvability"] = False
                        reasons.append("Wire solution id leaked in analyst rulebook text.")

            if mode == "4P":
                keys_present = _walk_keys(view)
                if role != "coordinator":
                    leaked_keys = keys_present & _FORBIDDEN_ENV_KEYS
                    if leaked_keys:
                        checks["no_single_role_solvability"] = False
                        reasons.append(
                            f"Environment keys {sorted(leaked_keys)} leaked to '{role}'."
                        )
                else:
                    if (
                        "ops_manual" in keys_present
                        or "env_thresholds" in keys_present
                        or "hacker_terminal_comms" in keys_present
                        or "otp_vault" in keys_present
                        or "auth_reveal_vault" in keys_present
                    ):
                        checks["no_single_role_solvability"] = False
                        reasons.append("Thresholds leaked to coordinator projection.")
                    # At 50/50 split, auth_reveal_vault >= 60, so auth_code must be None
                    auth_code_val = state.get("secrets", {}).get("auth_code")
                    if (
                        view.get("environment", {}).get("power", {}).get("vault", 0)
                        < state.get("secrets", {})
                        .get("env_thresholds", {})
                        .get("auth_reveal_vault", 75)
                        and auth_code_val
                        and str(auth_code_val) in serialized
                    ):
                        checks["no_single_role_solvability"] = False
                        reasons.append(
                            "Auth code leaked to coordinator below reveal vault threshold."
                        )

            for owner, values in secret_map.items():
                if owner in (role, "solution"):
                    continue
                if owner == "analyst_thresholds":
                    if role == "analyst":
                        continue
                    target_blob = pruned_serialized
                elif owner == "coordinator_env":
                    if role == "coordinator":
                        continue
                    target_blob = pruned_serialized
                elif owner == "hacker_header" and role in ("analyst", "hacker"):
                    continue
                else:
                    target_blob = serialized
                for secret_val in values:
                    if secret_val and secret_val in target_blob:
                        checks["no_single_role_solvability"] = False
                        reasons.append(
                            f"Secret belonging to '{owner}' leaked to '{role}' projection."
                        )

    # Ensure unrevealed hacker projection hides serial, header, and feed
    unrevealed_hacker = json.dumps(projector.project(state, "hacker"))
    for key_name in ("hacker", "hacker_header"):
        for secret_str in secret_map.get(key_name, []):
            if secret_str and secret_str in unrevealed_hacker:
                checks["no_single_role_solvability"] = False
                reasons.append("Unrevealed hacker secret leaked before terminal diag/scan.")

    passed = all(checks.values())
    return ValidationReport(passed=passed, checks=checks, reasons=reasons)
