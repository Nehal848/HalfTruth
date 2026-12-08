---
title: "Projection & Secrets Isolation"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_system_rescue.py, tests/test_traffic_leak_audit.py, tests/golden/
source: apps/game/projector.py, apps/game/rescue/projector.py, apps/game/broadcast.py
---

# Projection & Secrets Isolation

## Rule
Clients never receive `GameSession.world_state` directly. Every HTTP bootstrap and WebSocket broadcast passes through `apps/game/projector.py` (`project(state, role, ...)` for players; `project_judge(...)` for authenticated judges).

## What Each Role Sees
- **Hacker (`hacker`):** Terminal outputs (`diag` serial, `scan` encrypted feed + header, System Rescue `commands` telemetry), `systems.comms_online` (4P). Never sees solution keys, Analyst rulebooks, or Agent wire/keypad options.
- **Analyst (`analyst`):** Rulebooks (`wires` rules, `otp` header/LED decode tables), `ops_manual` thresholds (4P), System Rescue `rules` & `reference_table`. Has zero mutating game controls.
- **Field Agent (`agent`):** Physical module state (wire colours/patterns, LED colour, System Rescue `workspace` `initial_data` + shared `draft`). Never sees `secrets` or `validation_rules`.
- **Coordinator (`coordinator`, 4P only):** `environment` telemetry (`power`, `heat`, `vents`, `override`, `auth_code` only when `vault >= auth_reveal_vault`) + System Rescue `support_left`.
- **Judge (`judge`):** Authenticated via token (`GameSession.judge_token`), receives all role views plus `answer_key` / `validation_rules` on `game_<id>_judge` strictly after player groups receive their frames (`apps/game/broadcast.py`).

## Verified Safeguards
- Forbidden public keys (`secrets`, `hidden`, `validation_rules`, `expected_*`, `answer_key`, `solution`) are stripped by puzzle projectors (`apps/game/puzzles/*` and `apps/game/rescue/projector.py`).
- Static leak audits (`tests/test_traffic_leak_audit.py`, `tests/test_system_rescue.py`) and golden frame hashes (`tests/golden/test_golden_baselines.py`) assert zero leaks across seeds.
