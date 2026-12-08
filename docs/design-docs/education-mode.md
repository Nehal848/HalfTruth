---
title: "Education Mode Design (Legacy / Hidden from UI)"
status: deprecated
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_education_mode.py
source: apps/game/puzzles/quiz.py, apps/game/education_bank.py, docs/EDUCATION_IMPLEMENTATION_PLAN.md
---

# Education Mode (Deprecated in Lobby UI)

Per [ADR-002](decisions.md#adr-002-classic-mission-system-rescue-as-active-ui-modes-2026-12-08), the Atlas quiz-based Education mode was superseded in the user-facing selector UI (`templates/lobby/mission.html`, `static/js/mission.js`, `session.html`, `room.html`, `how_to_play.html`) by **Mission: System Rescue**.

Backend modules (`apps/game/puzzles/quiz.py`, `education_bank.py`, `education_rounds.py`, `quiz_generator.py`, `skins_loader.py`) remain intact for backward test parity (`tests/test_education_mode.py`, `tests/test_education_skins.py`, `tests/test_brief_additions.py`) until a future deprecation cleanup plan removes them.
