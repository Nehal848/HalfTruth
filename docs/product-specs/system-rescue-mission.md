---
title: "Mission: System Rescue Spec"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: tests/test_system_rescue.py
source: apps/game/rescue/, templates/game/_rescue_beats.html, content/rescue/*.json
---

# Mission: System Rescue (`mission_type = "system_rescue"`)

## Configuration (`/mission/` & `/session/`)
- **Subjects:** `networking`, `cybersecurity`, `python`, `biology`, `history`, `mixed`.
- **Lengths:** Short (`3`), Standard (`5`), Extended (`7`) challenges.
- **Difficulty Timers & Hints (`config/settings/base.py`):**
  - `easy`: 720s (12m), 3 hints, 5s hint penalty
  - `normal`: 720s (12m), 2 hints, 10s hint penalty
  - `hard`: 720s (12m), 1 hint, 15s hint penalty

## Gameplay Flow
- Each subject has 7 validated interactive challenges (`content/rescue/*.json`, 35 total) across `topology_connect`, `evidence_board`, `code_repair`, `diagram_hotspot`, and `sequence_arrange`.
- Shared squad progress strip + sector recap explanations (`+150 pts` per restored challenge) in `templates/game/_rescue_beats.html`.
- 4P Coordinator gains `rescue_support` actions (`stabilize` +15s, `isolate` -25 heat, `restart` clear lockout) bounded by `support_left` (`2` on Easy/Normal, `1` on Hard).
- Note: UI includes defensive zero-`eval`/`exec` Python trace patching (`code_repair`).
