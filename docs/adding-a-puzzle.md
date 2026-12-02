# Adding a New Puzzle

The puzzle engine routes all actions and projections through `apps/game/puzzles/registry.py`.

## Step-by-Step Guide

1. **Create the puzzle module** under `apps/game/puzzles/<name>.py` subclassing `Puzzle` (`apps/game/puzzles/base.py`):
   - Set `key`, `roles` (every role whose hidden info is required), and `actions` (`action_name -> tuple[roles]`).
   - Implement `generate(rng, mode, difficulty)` returning `{"public": ..., "secrets": ..., "hidden": {role: ...}, "status": "pending", "attempts": 0}`. Use only the supplied `rng`.
   - Implement `project(pstate, role)` returning strictly whitelisted fields for that role.
   - Implement `validate_payload(action, payload)` raising `InvalidPayload` on malformed inputs.
   - Implement `apply(role, action, payload, pstate)` returning `(new_pstate, feedback)` without mutating `pstate`. Return `{"result": "wrong"}` or `{"result": "rejected"}` (or override `is_strike(feedback)`) when a mistake causes a strike.
   - Implement `is_solved(pstate)` and `solve(pstate)` (returning a list of `{"role": ..., "action": ..., "payload": ...}` steps).
   - Implement `alternatives(pstate, role, rng, n)` and `solve_with_hidden(pstate, overrides)` so `apps/game/validator.py` can prove every role in `roles` is necessary.

2. **Register the puzzle:**
   - Call `register(MyPuzzle())` at module import time.
   - Import the module in `apps/game/puzzles/__init__.py`.

3. **Update difficulty settings** in `config/settings/base.py` (`PUZZLE_DIFFICULTY`) if your puzzle needs per-difficulty parameters.

4. **Update projector & secret collection** in `apps/game/projector.py`:
   - Expose role-specific projected fields under `private` in `project()` if needed.
   - Add the puzzle's secret values to `collect_secret_values()`.

5. **Add validator checks & team bot support:**
   - Extend `apps/game/validator.py` if the puzzle introduces new uniqueness/bounds invariants.
   - Extend `apps/game/bot.py` (`next_bot_actions`) so the team bot can solve the new puzzle using only role projections.

6. **Write tests:**
   - Determinism, payload validation, apply/strike behavior, validator rejection of broken variants, no-leak assertions, and end-to-end bot playthroughs.
