---
name: add-action
description: Add a new player/coordinator game action across registry, validator, projector, pipeline, tests, and docs.
---

# Add Game Action Skill

1. **Declare Role & Payload Contract:** Register the action and allowed roles in the puzzle (`apps/game/puzzles/*.py`) or `COORDINATOR_ACTIONS` (`apps/game/rules.py`).
2. **Validate Strictly:** Add deterministic payload checks in `validate_payload` / `Puzzle.validate_payload` raising `InvalidPayload` on bad shapes.
3. **Apply Purely (L1):** Implement state transition in `apply()` on a deep copy without DB/Redis/HTTP or hidden wall-clock calls.
4. **Update Whitelist & Projector:** If new keys appear in player views, update `apps/game/projector.py` and `tests/architecture/projector_whitelist.json`.
5. **Summarize Publicly:** Add sanitized event summaries in `apps/game/pipeline.py` and `apps/replay/classify.py`.
6. **Verify:** Regenerate `docs/generated/ws-protocol.md` via `scripts/generate-docs` and run `scripts/verify`.
