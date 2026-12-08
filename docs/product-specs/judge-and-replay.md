---
title: "Judge & Forensic Replay Spec"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: tests/test_spectator.py, tests/test_replay_db_and_views.py
source: apps/spectate/, apps/replay/
---

# Judge Dashboard & Forensic Replay

## Judge / Spectator View (`/spectate/<code>/?token=<judge_token>`)
- Token-authenticated, strictly read-only live view (`SpectatorConsumer` allows only `ping` and `sync`; mutations trigger `read_only` error and `4403` disconnect after 5 violations).
- Displays synchronized 2x2 role panes, raw God View, event feed, and Redis turnaround latency metrics (`/spectate/<code>/metrics.json`).
- Staff `/judge/` hub lists active & recent sessions.

## Forensic Replay (`/replay/<code>/` & `/replay/<code>/export.json`)
- Reconstructs full game frame-by-frame via `apps/replay/engine.py` using `initial_state` + `GameEventLog`.
- Verifies SHA-256 hash chain and deterministic final-state match.
- CLI tools: `python manage.py verify_replay [--all | ROOM]` and `python manage.py export_replay ROOM`.
