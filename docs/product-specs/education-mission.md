---
title: "Education Mission Spec (Deprecated)"
status: deprecated
owner: product
last_verified: 2026-12-08
verified_by: tests/test_education_mode.py
source: apps/game/puzzles/quiz.py, apps/game/education_bank.py
---

# Education Mission (`mission_type = "education"`)

Status: **Deprecated in UI** per [ADR-002](../design-docs/decisions.md#adr-002-classic-mission-system-rescue-as-active-ui-modes-2026-12-08). Removed from `/mission/` and `/session/` selectors so players pick only **Classic** or **Mission: System Rescue**. Backend quiz bank, `QuizPuzzle`, and `/room/<code>/quiz-preview/` endpoints remain covered by `tests/test_education_mode.py` pending future retirement.
