"""Deterministic reference doc generator from Django routes, models, settings, and AST."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if not os.environ.get("DJANGO_SETTINGS_MODULE"):
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.dev"
    os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
    os.environ.setdefault("REDIS_URL", "memory://")
    os.environ.setdefault("USE_IN_MEMORY_CHANNEL_LAYER", "1")
    os.environ.setdefault("SECRET_KEY", "docs-generator-placeholder-key-not-for-runtime")

import django  # noqa: E402
from django.apps import apps as django_apps  # noqa: E402

if not django_apps.ready:
    django.setup()

from apps.game import puzzles as _loaded_puzzles  # noqa: E402, F401
from apps.game import rules  # noqa: E402
from apps.game.puzzles import registry  # noqa: E402
from config.settings import base as base_settings  # noqa: E402
from tests.golden.snapshot_helpers import extract_interface_snapshots  # noqa: E402

_SECRET_SUBSTRINGS = ("SECRET", "PASSWORD", "TOKEN", "KEY", "DSN", "CREDENTIAL")
_ENV_DEPENDENT_SETTINGS = frozenset(
    {
        "DATABASES",
        "DATABASE_URL",
        "REDIS_URL",
        "CHANNEL_LAYERS",
        "ALLOWED_HOSTS",
        "CSRF_TRUSTED_ORIGINS",
        "DEBUG",
        "BASE_DIR",
        "STATICFILES_DIRS",
        "STATIC_ROOT",
        "TEMPLATES",
        "WEBRTC_ICE_SERVERS",
        "WEBRTC_TURN_URLS",
        "WEBRTC_TURN_USERNAME",
        "WEBRTC_TURN_CREDENTIAL",
    }
)


def _safe_setting_repr(name: str, val: Any) -> str:
    if name in _ENV_DEPENDENT_SETTINGS:
        return "`<env-configured>`"
    if any(tok in name for tok in _SECRET_SUBSTRINGS) and isinstance(val, str) and val:
        return "`<redacted>`"
    txt = repr(val).replace("|", "\\|").replace("\n", " ")
    if len(txt) > 90:
        txt = txt[:87] + "..."
    return f"`{txt}`"


def render_all_docs() -> dict[str, str]:
    """Return mapping of filename -> Markdown text for docs/generated/."""
    snap = extract_interface_snapshots()

    # 1. index.md
    index_md = "\n".join(
        [
            "# Generated Reference Documentation",
            "",
            "> **Do not edit files in `docs/generated/` by hand.** Regenerate via `scripts/generate-docs` (`scripts/generate-docs.ps1`).",
            "",
            "- [Database Schema (`db-schema.md`)](db-schema.md)",
            "- [HTTP Routes (`routes.md`)](routes.md)",
            "- [WebSocket Protocol (`ws-protocol.md`)](ws-protocol.md)",
            "- [Settings & Defaults (`settings.md`)](settings.md)",
            "- [Error Codes (`error-codes.md`)](error-codes.md)",
            "- [Rate Limits (`rate-limits.md`)](rate-limits.md)",
            "",
        ]
    )

    # 2. routes.md
    routes_lines = [
        "# Generated HTTP Routes",
        "",
        "> Auto-generated from `config/urls.py`. Do not hand-edit.",
        "",
        "| Route Pattern | URL Name | Handler |",
        "|---|---|---|",
    ]
    for r in snap["routes"]:
        routes_lines.append(f"| `{r['route']}` | `{r['name']}` | `{r['callback']}` |")
    routes_lines.append("")

    # 3. ws-protocol.md
    ws_lines = [
        "# Generated WebSocket Message Types & Game Actions",
        "",
        "> Auto-generated from `apps/*/consumers.py` and `apps/game/rules.py`. Do not hand-edit.",
        "",
        "## Consumer Message `type` Identifiers",
        "",
    ]
    for msg_type in snap["ws_message_types"]:
        ws_lines.append(f"- `{msg_type}`")
    ws_lines.extend(
        [
            "",
            "## Registered Game Actions",
            "",
            "| Action | Allowed Roles | Scope |",
            "|---|---|---|",
        ]
    )
    action_table = registry.action_table()
    for act in sorted(action_table):
        roles_str = ", ".join(action_table[act])
        scope = "4P only" if act in rules.FOUR_P_ONLY_ACTIONS else "All modes"
        ws_lines.append(f"| `{act}` | `{roles_str}` | {scope} |")
    for act in sorted(rules.COORDINATOR_ACTIONS):
        ws_lines.append(f"| `{act}` | `coordinator` | 4P only |")
    for act in sorted(rules.SYNC_BONUS_ACTIONS):
        ws_lines.append(f"| `{act}` | `agent, coordinator` | Education |")
    ws_lines.append("")

    # 4. settings.md
    settings_lines = [
        "# Generated Settings & Defaults (`config/settings/base.py`)",
        "",
        "> Auto-generated from `config/settings/base.py`. Secret-like values are redacted.",
        "",
        "| Setting Key | Default Summary |",
        "|---|---|",
    ]
    for key in snap["settings_keys"]:
        val = getattr(base_settings, key, None)
        settings_lines.append(f"| `{key}` | {_safe_setting_repr(key, val)} |")
    settings_lines.append("")

    # 5. error-codes.md
    err_lines = [
        "# Generated Machine Error Codes",
        "",
        "> Auto-generated from `WSFrameError`, `RuleError`, `InvalidPayload`, `ActionError`, and error dicts in `apps/`.",
        "",
    ]
    for code in snap["error_codes"]:
        err_lines.append(f"- `{code}`")
    err_lines.append("")

    # 6. rate-limits.md
    rl_keys = [
        k for k in snap["settings_keys"] if "RATE" in k or "LIMIT" in k or "MAX_" in k or "CAP" in k
    ]
    rl_lines = [
        "# Generated Rate Limits & Resource Caps",
        "",
        "> Auto-generated from `config/settings/base.py`.",
        "",
        "| Setting Key | Value |",
        "|---|---|",
    ]
    for k in rl_keys:
        rl_lines.append(f"| `{k}` | {_safe_setting_repr(k, getattr(base_settings, k, None))} |")
    rl_lines.append("")

    # 7. db-schema.md
    db_lines = [
        "# Generated Database Schema (`apps/*`)",
        "",
        "> Auto-generated from Django model metadata.",
        "",
    ]
    for app_cfg in sorted(django_apps.get_app_configs(), key=lambda c: c.label):
        if not app_cfg.name.startswith("apps."):
            continue
        models = sorted(app_cfg.get_models(), key=lambda m: m.__name__)
        if not models:
            continue
        for model in models:
            db_lines.append(f"## `{model._meta.label}` (table `{model._meta.db_table}`)")
            db_lines.append("")
            db_lines.append("| Field | Type | Null | Indexed / Unique |")
            db_lines.append("|---|---|---|---|")
            for field in model._meta.get_fields():
                if not hasattr(field, "get_internal_type"):
                    continue
                ftype = field.get_internal_type()
                null_flag = "yes" if getattr(field, "null", False) else "no"
                idx_flag = (
                    "unique"
                    if getattr(field, "unique", False)
                    else ("index" if getattr(field, "db_index", False) else "-")
                )
                db_lines.append(f"| `{field.name}` | `{ftype}` | {null_flag} | {idx_flag} |")
            db_lines.append("")

    return {
        "index.md": index_md,
        "routes.md": "\n".join(routes_lines),
        "ws-protocol.md": "\n".join(ws_lines),
        "settings.md": "\n".join(settings_lines),
        "error-codes.md": "\n".join(err_lines),
        "rate-limits.md": "\n".join(rl_lines),
        "db-schema.md": "\n".join(db_lines),
    }


def write_generated_docs(target_dir: Path | None = None) -> list[str]:
    """Write all generated Markdown files to `target_dir` and return sorted filenames."""
    out_dir = target_dir or (ROOT / "docs" / "generated")
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered = render_all_docs()
    for name, body in rendered.items():
        (out_dir / name).write_text(body, encoding="utf-8")
    return sorted(rendered.keys())


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    written = write_generated_docs(dest)
    print(f"Generated {len(written)} docs: {', '.join(written)}")
