"""Canonical JSON serialization and SHA-256 helpers for tamper-evident logs and replay."""

import hashlib
import json
from typing import Any


def canonical_json(obj: Any) -> str:
    """Serialize `obj` deterministically with sorted keys and ASCII escaping."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_hex(text: str) -> str:
    """Return the lowercase 64-char hex SHA-256 digest of UTF-8 `text`."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
