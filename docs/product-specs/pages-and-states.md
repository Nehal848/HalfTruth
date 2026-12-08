---
title: "Pages, Routes & UI States"
status: verified
owner: frontend
last_verified: 2026-12-08
verified_by: tests/golden/test_golden_baselines.py, tests/test_lobby_views.py
source: config/urls.py, templates/
---

# Pages & UI States

| Route | Template | States Covered |
|---|---|---|
| `/` | `templates/lobby/landing.html` | Green terminal intro (`px-intro`, replays on reload), glitch splash (`px-glitch-splash`), Three.js 3D command table (`#px-gl-stage`), solo practice teaser, active membership resume card, `join_error` alert |
| `/mission/` | `templates/lobby/mission.html` | 2-mode selector (`System Rescue`, `Classic`), subject & length picker (3/5/7) |
| `/session/` | `templates/lobby/session.html` | Create/Join toggle, difficulty/mode pills, active room conflict modal |
| `/room/<code>/` | `templates/lobby/room.html` | Role claim cards, ready toggles, host start/mode/kick controls, judge link generator, mic check |
| `/play/<code>/` | `templates/game/play.html` | HUD, `_rescue_beats.html`, `_role_hints.html`, role workspace (`hacker`/`analyst`/`agent`/`coordinator`), `_presence.html` WebRTC voice, `_events.html`, `_end_screen.html` (dark opaque WON/LOST/System Failure overlay), `_help_drawer.html` |
| `/spectate/<code>/` | `templates/spectate/dashboard.html` | Read-only 2x2 role panes, God View, metrics & event stream |
| `/replay/<code>/` | `templates/replay/view.html` | Deterministic scrubber, play/pause, speed controls, chain verdict |
| `/how-to-play/`, `/roles/` | `templates/lobby/how_to_play.html`, `roles.html` | Rules manual and role exploration |

> Note: `templates/game/play_placeholder.html` and `templates/lobby/room_blocked.html` are legacy fallback templates tracked in `tech-debt-tracker.md` (`GAP-05`).
