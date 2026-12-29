"""Topic-themed presentation skin loader and validator for Education mode."""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.conf import settings

SKINS_DIR = Path(settings.BASE_DIR) / "apps" / "game" / "skins"
PRESET_SKIN_TOPICS = ("networking", "cybersecurity", "python", "biology", "history")

GENERIC_CLASSIC_SKIN: dict[str, Any] = {
    "topic": "Classic",
    "serial_label": "SERIAL NUMBER",
    "feed_style": "telemetry",
    "wire_names": ["ALPHA", "BETA", "GAMMA", "DELTA", "EPSILON", "ZETA"],
    "header_names": ["PING", "SYNC", "SCAN", "AUTH", "NODE", "LINK", "PASS", "FAIL"],
    "terminal_flavour": {
        "diag": "hardware diagnostics complete",
        "scan": "capturing encrypted feed...",
    },
    "glossary": [],
}


def validate_skin(data: dict[str, Any]) -> tuple[bool, str]:
    """Validate that a skin JSON object conforms to the presentation skin schema."""
    if not isinstance(data, dict):
        return False, "skin_not_dict"
    required = (
        "topic",
        "serial_label",
        "feed_style",
        "wire_names",
        "header_names",
        "terminal_flavour",
        "glossary",
    )
    for key in required:
        if key not in data:
            return False, f"missing_{key}"

    if not isinstance(data["topic"], str) or not data["topic"].strip():
        return False, "invalid_topic"
    if not isinstance(data["serial_label"], str) or not data["serial_label"].strip():
        return False, "invalid_serial_label"
    if not isinstance(data["feed_style"], str) or not data["feed_style"].strip():
        return False, "invalid_feed_style"

    wire_names = data["wire_names"]
    if (
        not isinstance(wire_names, list)
        or len(wire_names) < 4
        or not all(isinstance(w, str) and w.strip() for w in wire_names)
    ):
        return False, "invalid_wire_names"

    header_names = data["header_names"]
    if (
        not isinstance(header_names, list)
        or len(header_names) < 4
        or not all(isinstance(h, str) and h.strip() for h in header_names)
    ):
        return False, "invalid_header_names"

    flavour = data["terminal_flavour"]
    if (
        not isinstance(flavour, dict)
        or not isinstance(flavour.get("diag"), str)
        or not flavour["diag"].strip()
        or not isinstance(flavour.get("scan"), str)
        or not flavour["scan"].strip()
    ):
        return False, "invalid_terminal_flavour"

    glossary = data["glossary"]
    if not isinstance(glossary, list):
        return False, "invalid_glossary"
    for entry in glossary:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("term"), str)
            or not entry["term"].strip()
            or not isinstance(entry.get("def"), str)
            or not entry["def"].strip()
        ):
            return False, "invalid_glossary_entry"

    return True, "ok"


@lru_cache(maxsize=1)
def load_all_skins() -> dict[str, dict[str, Any]]:
    """Load and validate all preset JSON skins from apps/game/skins/."""
    loaded: dict[str, dict[str, Any]] = {}
    for slug in PRESET_SKIN_TOPICS:
        path = SKINS_DIR / f"{slug}.json"
        if not path.exists():
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        ok, reason = validate_skin(raw)
        if not ok:
            raise ValueError(f"Invalid skin '{slug}.json': {reason}")
        loaded[slug] = raw
    return loaded


def get_skin_for_topic(topic: str) -> dict[str, Any]:
    """Return a copy of the preset skin for `topic`, or generic Classic skin for custom topics."""
    slug = str(topic or "").strip().lower()
    skins = load_all_skins()
    if slug in skins:
        return copy.deepcopy(skins[slug])
    return copy.deepcopy(GENERIC_CLASSIC_SKIN)
