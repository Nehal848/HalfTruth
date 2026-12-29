"""Phase 2 mechanical architecture boundary tests with shrinking baseline ratchet."""

from __future__ import annotations

import ast
import json
import random
import re
from pathlib import Path

from apps.game import generator, projector, rules
from apps.game import puzzles as _loaded_puzzles  # noqa: F401
from apps.game.puzzles import registry
from apps.game.rescue.engine import ChallengeEngine

ROOT = Path(__file__).resolve().parents[2]
ARCH_DIR = Path(__file__).resolve().parent


def _load_baseline() -> dict[str, list[str]]:
    return json.loads((ARCH_DIR / "baseline.json").read_text(encoding="utf-8"))


def _load_whitelist() -> dict:
    return json.loads((ARCH_DIR / "projector_whitelist.json").read_text(encoding="utf-8"))


def _imports_in_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


def _l1_domain_files() -> list[Path]:
    return sorted(
        [
            *ROOT.joinpath("apps/game/puzzles").glob("*.py"),
            *ROOT.joinpath("apps/game/rescue").glob("*.py"),
            ROOT / "apps/game/rules.py",
            ROOT / "apps/game/validator.py",
            ROOT / "apps/game/environment.py",
            ROOT / "apps/game/sequence.py",
            ROOT / "apps/game/canonical.py",
            ROOT / "apps/game/projector.py",
            ROOT / "apps/replay/engine.py",
            ROOT / "apps/replay/classify.py",
        ]
    )


def _l2_service_files() -> list[Path]:
    return sorted(
        [
            ROOT / "apps/game/pipeline.py",
            ROOT / "apps/game/broadcast.py",
            ROOT / "apps/game/generator.py",
            ROOT / "apps/game/services.py",
            ROOT / "apps/game/models.py",
            ROOT / "apps/game/bot.py",
            ROOT / "apps/game/events.py",
            ROOT / "apps/game/metrics.py",
            ROOT / "apps/game/presence.py",
            ROOT / "apps/game/management/commands/run_supervisor.py",
        ]
    )


def test_l0_foundation_does_not_import_higher_layers() -> None:
    """L0 Foundation helpers (apps/core except views/urls) must not depend on higher apps."""
    baseline = set(_load_baseline()["l0_imports"])
    found: set[str] = set()
    for path in sorted(ROOT.joinpath("apps/core").glob("*.py")):
        if path.name in {"views.py", "urls.py", "consumers.py", "apps.py"}:
            continue
        rel = path.relative_to(ROOT).as_posix()
        for mod in _imports_in_file(path):
            if mod.startswith(
                ("apps.game", "apps.lobby", "apps.spectate", "apps.replay", "apps.demo")
            ):
                top = ".".join(mod.split(".")[:3])
                found.add(f"{rel} -> {top}")

    extra = sorted(found - baseline)
    stale = sorted(baseline - found)
    assert not extra, "Layer violation in L0 Foundation:\n" + "\n".join(
        f"  - {item}: Core helpers must stay independent of feature/game apps so every layer can import L0 cleanly. Extract a shared helper or inject callbacks. See docs/architecture/LAYERS.md."
        for item in extra
    )
    assert not stale, (
        "Stale baseline entries in tests/architecture/baseline.json (l0_imports): "
        f"remove fixed violations {stale} so the ratchet shrinks. See docs/architecture/LAYERS.md."
    )


def test_l1_domain_has_no_forbidden_imports() -> None:
    """L1 Pure Domain modules must never import ORM, Channels, Redis, HTTP, or feature apps."""
    forbidden = (
        "django.db",
        "channels",
        "redis",
        "django.http",
        "apps.lobby",
        "apps.spectate",
        "apps.replay.services",
        "apps.replay.views",
        "apps.demo",
    )
    violations: list[str] = []
    for path in _l1_domain_files():
        rel = path.relative_to(ROOT).as_posix()
        for mod in _imports_in_file(path):
            if any(mod == f or mod.startswith(f + ".") for f in forbidden):
                violations.append(
                    f"{rel} imports {mod}. Domain code must stay pure so deterministic replay can "
                    "run without DB, Redis, or HTTP. Pass plain data in as arguments and perform I/O "
                    "in apps/game/pipeline.py. See docs/architecture/LAYERS.md."
                )
    assert not violations, "\n".join(violations)


def test_l1_domain_has_no_wall_clock_random_or_uuid_calls() -> None:
    """L1 Pure Domain must receive timestamps, RNG instances, and IDs as explicit arguments."""
    baseline = set(_load_baseline()["l1_clock_or_uuid"])
    found: set[str] = set()
    pat = re.compile(r"\b(time\.time|datetime\.now|timezone\.now|uuid4)\b")
    for path in _l1_domain_files():
        rel = path.relative_to(ROOT).as_posix()
        txt = path.read_text(encoding="utf-8")
        for hit in pat.findall(txt):
            found.add(f"{rel} -> {hit}")

    extra = sorted(found - baseline)
    stale = sorted(baseline - found)
    assert not extra, "Determinism violation in L1 Domain:\n" + "\n".join(
        f"  - {item}: Domain modules must never read wall-clock time or UUID globals directly; "
        "pass `now` / `ctx` / `rng` from L2 Services so replay stays deterministic. See docs/golden-principles/determinism.md."
        for item in extra
    )
    assert (
        not stale
    ), f"Stale baseline entries in baseline.json (l1_clock_or_uuid): remove {stale}. See docs/architecture/LAYERS.md."


def test_l2_services_do_not_import_delivery_layer() -> None:
    """L2 Services must not import L4 Delivery modules (views, consumers, templates)."""
    violations: list[str] = []
    for path in _l2_service_files():
        rel = path.relative_to(ROOT).as_posix()
        for mod in _imports_in_file(path):
            if mod.endswith((".views", ".consumers", ".urls")) or mod.startswith(
                "django.shortcuts"
            ):
                violations.append(
                    f"{rel} imports {mod}. L2 Services must not depend on L4 HTTP/WebSocket delivery modules; "
                    "keep orchestration reusable from CLI commands and tests. See docs/architecture/LAYERS.md."
                )
    assert not violations, "\n".join(violations)


def test_l3_feature_apps_do_not_cross_import_internals() -> None:
    """Feature apps (lobby, spectate, replay, demo) must stay isolated behind services."""
    features = ("lobby", "spectate", "replay", "demo")
    baseline = set(_load_baseline()["l3_cross_feature_imports"])
    found: set[str] = set()

    for feat in features:
        for path in sorted(ROOT.joinpath("apps", feat).rglob("*.py")):
            if "migrations" in path.parts:
                continue
            rel = path.relative_to(ROOT).as_posix()
            for mod in _imports_in_file(path):
                if mod.startswith("apps."):
                    parts = mod.split(".")
                    if len(parts) >= 2 and parts[1] in features and parts[1] != feat:
                        top = ".".join(parts[:3]) if len(parts) >= 3 else mod
                        found.add(f"{rel} -> {top}")

    extra = sorted(found - baseline)
    stale = sorted(baseline - found)
    assert not extra, "Cross-feature import violation in L3/L4:\n" + "\n".join(
        f"  - {item}: Feature apps must not reach into another feature's modules directly; "
        "route shared helpers through L2 apps/game/services or an explicit public interface. See docs/architecture/LAYERS.md."
        for item in extra
    )
    assert (
        not stale
    ), f"Stale baseline entries in baseline.json (l3_cross_feature_imports): remove {stale}."


def test_l4_consumers_and_views_do_not_leak_raw_world_state() -> None:
    """Views and consumers must project world_state via projector.project rather than reading it directly."""
    baseline = set(_load_baseline()["l4_direct_world_state_access"])
    found: set[str] = set()
    for path in sorted(
        [
            *ROOT.joinpath("apps").glob("*/views.py"),
            *ROOT.joinpath("apps").glob("*/consumers.py"),
        ]
    ):
        rel = path.relative_to(ROOT).as_posix()
        txt = path.read_text(encoding="utf-8")
        if "world_state" in txt:
            found.add(f"{rel}:world_state")

    extra = sorted(found - baseline)
    stale = sorted(baseline - found)
    assert not extra, "Projection boundary violation in L4 Delivery:\n" + "\n".join(
        f"  - {item}: Views and WebSocket consumers must call apps/game/projector.py instead of "
        "reading raw world_state directly. See docs/golden-principles/projection.md."
        for item in extra
    )
    assert (
        not stale
    ), f"Stale baseline entries in baseline.json (l4_direct_world_state_access): remove {stale}."


def test_projector_output_keys_match_checked_in_whitelist() -> None:
    """Any new key emitted by projector.project() must be explicitly added to projector_whitelist.json."""
    wl = _load_whitelist()
    top_allowed = set(wl["top_level"])

    for mode in ("3P", "4P"):
        st = generator.generate_valid_state(101, mode=mode, difficulty="normal")
        roles = ("hacker", "analyst", "agent") + (("coordinator",) if mode == "4P" else ())
        for role in roles:
            proj = projector.project(st, role)
            _assert_role_keys(proj, role, top_allowed, wl["roles"][role])

    rst = {
        "meta": {
            "seed": 101,
            "final_seed": 101,
            "attempts": 1,
            "mode": "4P",
            "difficulty": "normal",
            "mission_type": "system_rescue",
        },
        "mission": {"type": "system_rescue", "subject": "networking", "rounds": 3},
        "puzzles": {
            "rescue": ChallengeEngine.build_pstate(
                subject="networking", count=3, difficulty="normal", rng=random.Random("101:rescue")
            )
        },
        "rescue_meta": {
            "subject": "networking",
            "subject_name": "Networking",
            "mission_title": "Restore the Network",
            "hints_left": 2,
            "support_left": 2,
            "hint_cost_s": 10,
        },
        "strikes": 0,
        "max_strikes": 3,
        "progress": {"solved": 0, "required": 3},
        "log": [],
        "environment": generator.generate_valid_state(101, mode="4P", difficulty="normal")[
            "environment"
        ],
        "secrets": generator.generate_valid_state(101, mode="4P", difficulty="normal")["secrets"],
    }
    for role in ("hacker", "analyst", "agent", "coordinator"):
        proj = projector.project(rst, role)
        _assert_role_keys(proj, role, top_allowed, wl["roles"][role])


def _assert_role_keys(proj: dict, role: str, top_allowed: set[str], spec: dict) -> None:
    extra_top = set(proj.keys()) - top_allowed
    extra_role_top = set(proj.keys()) - set(spec["top"])
    extra_priv = set(proj.get("private", {}).keys()) - set(spec["private"])
    extra_sys = set(proj.get("systems", {}).keys()) - set(spec["systems"])
    extra_rescue = set(proj.get("puzzles", {}).get("rescue", {}).keys()) - set(spec["rescue"])
    assert (
        not extra_top
        and not extra_role_top
        and not extra_priv
        and not extra_sys
        and not extra_rescue
    ), (
        f"Projector whitelist violation for role '{role}': "
        f"top={sorted(extra_top | extra_role_top)} priv={sorted(extra_priv)} "
        f"sys={sorted(extra_sys)} rescue={sorted(extra_rescue)}. "
        "Review projection safety first and update tests/architecture/projector_whitelist.json if intentional. "
        "See docs/golden-principles/projection.md."
    )


def test_every_registered_action_has_roles_and_validator() -> None:
    """Every puzzle and coordinator action must declare allowed roles and be handled by validate_payload."""
    all_actions: set[str] = set()
    for act, roles_tuple in registry.action_table().items():
        assert len(roles_tuple) > 0, (
            f"Registered action '{act}' has empty allowed-roles tuple. "
            "See docs/golden-principles/pipeline.md."
        )
        all_actions.add(act)
    all_actions.update(rules.COORDINATOR_ACTIONS)
    all_actions.update(rules.SYNC_BONUS_ACTIONS)

    for act in sorted(all_actions):
        # Verify validate_payload recognizes the action rather than throwing UnknownAction
        try:
            rules.validate_payload(
                act, {}
            )  # invalid payload raises InvalidPayload, not UnknownAction
        except rules.UnknownAction as exc:
            raise AssertionError(
                f"Registered action '{act}' failed validate_payload lookup ({exc}). "
                "Add payload validation in apps/game/rules.py or the puzzle module. See docs/golden-principles/pipeline.md."
            ) from exc
        except rules.InvalidPayload:
            pass


def test_templates_escape_user_text_no_safe_or_xhtml() -> None:
    """Templates must never use Django |safe or Alpine x-html on dynamic content."""
    offenders: list[str] = []
    for tpl in sorted(ROOT.joinpath("templates").rglob("*.html")):
        txt = tpl.read_text(encoding="utf-8")
        if "|safe" in txt or "x-html" in txt:
            offenders.append(tpl.relative_to(ROOT).as_posix())
    assert not offenders, (
        f"XSS escaping rule violation in templates {offenders}: "
        "replace |safe and x-html with escaped template tags or x-text. See docs/golden-principles/escaping.md."
    )
