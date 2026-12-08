---
title: "Mission: System Rescue Design"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_system_rescue.py, content/rescue/*.json
source: apps/game/rescue/, apps/game/puzzles/rescue.py, docs/SYSTEM_RESCUE_PLAN.md
---

# Mission: System Rescue (Shared Challenge Engine)

## Overview
Interactive cooperative puzzle mode across 5 subjects (`networking`, `cybersecurity`, `python`, `biology`, `history`, plus `mixed`), selectable in Short (3), Standard (5), or Extended (7) challenge runs on Easy (20m / 3 hints), Normal (15m / 2 hints), or Hard (12m / 1 hint).

## Challenge Archetypes (`apps/game/rescue/validator.py`)
1. `topology_connect`: Wire router/switch/server edges + assign subnet IP choices.
2. `evidence_board`: Select forensic/phishing log evidence items + choose defensive action.
3. `code_repair`: Locate bug line + select patch (`fix_and_output`), trace output (`predict_output`), or reorder statements (`reorder_lines`) without `eval()`/`exec()`.
4. `diagram_hotspot`: Match SVG cell/map coordinates to scientific/historical labels.
5. `sequence_arrange`: Reorder chronological/biological steps + optional archive cipher key.

## Security & Role Isolation
- All 35 challenges (7 per subject) live in `content/rescue/<subject>.json` and pass strict schema validation (`apps/game/rescue/schemas.py`).
- `ChallengeProjector` sends `terminal_outputs` + diagnostic commands to Hacker, rules/reference tables to Analyst, sanitized `initial_data` workspace + shared `draft` to Field Agent, and `support_left` / facility status to Coordinator (4P).
