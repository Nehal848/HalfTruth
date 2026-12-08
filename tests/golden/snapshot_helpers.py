"""Deterministic snapshot builders for Phase 0 golden tests."""

from __future__ import annotations

import ast
import copy
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

from apps.game import bot, environment, generator, projector, rules
from apps.game.canonical import canonical_json, sha256_hex
from apps.game.puzzles.base import ActionContext
from apps.game.rescue.engine import ChallengeEngine
from config.settings import base as base_settings

ROOT = Path(__file__).resolve().parents[2]
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
GOLDEN_SEEDS = (101, 202, 303)
PLAYTHROUGH_SEEDS = (101, 202)
MODES = ("3P", "4P")
DIFFICULTIES = ("easy", "normal", "hard")


def compute_initial_state_hashes() -> dict[str, dict[str, str]]:
    """Hash deterministic initial states across seeds, modes, difficulties, and rescue banks."""
    classic_hashes: dict[str, str] = {}
    rescue_hashes: dict[str, str] = {}
    for mode in MODES:
        for diff in DIFFICULTIES:
            for seed in GOLDEN_SEEDS:
                key = f"{mode}:{diff}:{seed}"
                state = generator.generate_valid_state(seed, mode=mode, difficulty=diff)
                classic_hashes[key] = sha256_hex(canonical_json(state))
            for subj in ("networking", "mixed"):
                rkey = f"{mode}:{diff}:{subj}:{GOLDEN_SEEDS[0]}"
                rng = random.Random(f"{GOLDEN_SEEDS[0]}:rescue:{subj}:5:{diff}")
                pstate = ChallengeEngine.build_pstate(
                    subject=subj,
                    count=5,
                    difficulty=diff,
                    rng=rng,
                )
                rescue_hashes[rkey] = sha256_hex(canonical_json(pstate))
    return {"classic": classic_hashes, "system_rescue": rescue_hashes}


def _roles_for_mode(mode: str) -> tuple[str, ...]:
    if mode == "4P":
        return ("hacker", "analyst", "agent", "coordinator")
    return ("hacker", "analyst", "agent")


def compute_playthrough_hashes() -> dict[str, dict[str, Any]]:
    """Run scripted 3P & 4P Classic playthroughs and hash every role frame + final state."""
    out: dict[str, dict[str, Any]] = {}
    for seed in PLAYTHROUGH_SEEDS:
        # 3P scripted bot playthrough
        state3 = generator.generate_valid_state(seed, mode="3P", difficulty="normal")
        dur3_ms = int(settings.GAME_DURATION_SECONDS["3P"]["normal"]) * 1000
        frames3: list[dict[str, str]] = []
        now_ms = 0
        for _ in range(20):
            now_dt = EPOCH + timedelta(milliseconds=now_ms)
            projs = {
                r: projector.project(
                    state3,
                    r,
                    started_at=EPOCH,
                    now=now_dt,
                    duration_ms=dur3_ms,
                )
                for r in _roles_for_mode("3P")
            }
            frames3.append(
                {r: sha256_hex(canonical_json(projs[r])) for r in _roles_for_mode("3P")}
            )
            outcome = rules.check_outcome(state3)
            if outcome is not None:
                break
            acts = bot.next_bot_actions(projs)
            if not acts:
                break
            for act in acts:
                now_ms += 5_000
                ctx = ActionContext(
                    now_ms=now_ms, started_ms=0, mode="3P", difficulty="normal"
                )
                state3, _ = rules.apply(
                    act["role"], act["action"], act["payload"], state3, ctx=ctx
                )
        out[f"3P:normal:{seed}"] = {
            "outcome": rules.check_outcome(state3),
            "frame_hashes": frames3,
            "final_state_hash": sha256_hex(canonical_json(state3)),
        }

        # 4P scripted playthrough (mirrors bot.simulate_4p_with_bot logic with frame hashing)
        state4 = generator.generate_valid_state(seed, mode="4P", difficulty="normal")
        state4_cur = copy.deepcopy(state4)
        dur4_ms = int(settings.GAME_DURATION_SECONDS["4P"]["normal"]) * 1000
        frames4: list[dict[str, str]] = []
        memory: dict[str, Any] = {}
        now4_ms = 0
        rng = random.Random(f"golden4p:{seed}")
        for step_idx in range(120):
            jitter = rng.randint(-500, 1000) if step_idx > 0 else 0
            now4_ms += max(1000, 4_000 + jitter)
            ctx = ActionContext(now_ms=now4_ms, started_ms=0, mode="4P", difficulty="normal")
            state4_cur, _ = rules.prepare(state4_cur, ctx)
            now4_dt = EPOCH + timedelta(milliseconds=now4_ms)
            projs4 = {
                r: projector.project(
                    state4_cur,
                    r,
                    started_at=EPOCH,
                    now=now4_dt,
                    duration_ms=dur4_ms,
                )
                for r in _roles_for_mode("4P")
            }
            frames4.append(
                {r: sha256_hex(canonical_json(projs4[r])) for r in _roles_for_mode("4P")}
            )
            if rules.check_outcome(state4_cur) is not None or now4_ms >= dur4_ms:
                break
            rem_ms = max(0, dur4_ms - now4_ms)
            act4 = bot._competent_next_step(projs4, memory, now4_ms, rem_ms, "normal")
            if act4 is not None:
                state4_cur, _ = rules.apply(
                    act4["role"], act4["action"], act4["payload"], state4_cur, ctx=ctx
                )
                if rules.check_outcome(state4_cur) is not None:
                    now4_dt = EPOCH + timedelta(milliseconds=now4_ms)
                    end_projs = {
                        r: projector.project(
                            state4_cur,
                            r,
                            started_at=EPOCH,
                            now=now4_dt,
                            duration_ms=dur4_ms,
                        )
                        for r in _roles_for_mode("4P")
                    }
                    frames4.append(
                        {r: sha256_hex(canonical_json(end_projs[r])) for r in _roles_for_mode("4P")}
                    )
                    break
        out[f"4P:normal:{seed}"] = {
            "outcome": rules.check_outcome(state4_cur),
            "frame_hashes": frames4,
            "final_state_hash": sha256_hex(canonical_json(state4_cur)),
        }
    return out


def _walk_urls(urlpatterns: list[Any], prefix: str = "") -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in urlpatterns:
        if isinstance(item, URLPattern):
            rows.append(
                {
                    "route": prefix + str(item.pattern),
                    "name": item.name or "",
                    "callback": getattr(item.callback, "__name__", str(item.callback)),
                }
            )
        elif isinstance(item, URLResolver):
            rows.extend(_walk_urls(item.url_patterns, prefix + str(item.pattern)))
    return rows


def extract_interface_snapshots() -> dict[str, Any]:
    """Snapshot HTTP routes, WS message types, error codes, and settings keys."""
    routes = sorted(
        _walk_urls(get_resolver().url_patterns),
        key=lambda r: (r["route"], r["name"]),
    )

    ws_types: set[str] = set()
    for path in sorted((ROOT / "apps").glob("**/consumers.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values, strict=False):
                    if (
                        isinstance(k, ast.Constant)
                        and k.value == "type"
                        and isinstance(v, ast.Constant)
                        and isinstance(v.value, str)
                    ):
                        ws_types.add(v.value)

    error_codes: set[str] = set()
    for path in sorted((ROOT / "apps").rglob("*.py")):
        if "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if (
                        kw.arg == "code"
                        and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)
                    ):
                        error_codes.add(kw.value.value)
                func_name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if (
                    func_name in {"WSFrameError", "RuleError", "InvalidPayload", "ActionError"}
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                    and "_" in node.args[0].value
                ):
                    error_codes.add(node.args[0].value)
            if isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values, strict=False):
                    if (
                        isinstance(k, ast.Constant)
                        and k.value == "code"
                        and isinstance(v, ast.Constant)
                        and isinstance(v.value, str)
                    ):
                        error_codes.add(v.value)

    settings_keys = sorted(
        name for name in dir(base_settings) if name.isupper() and not name.startswith("_")
    )

    return {
        "routes": routes,
        "ws_message_types": sorted(ws_types),
        "error_codes": sorted(error_codes),
        "settings_keys": settings_keys,
        "env_config_keys": sorted(environment.get_env_config("normal").keys()),
    }
