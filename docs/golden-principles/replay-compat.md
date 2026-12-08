# GP-09: Replay Compatibility

Changing puzzle generation, scoring, environment math, or projection payloads impacts deterministic forensic replay.

## DO
- Bump `ENGINE_VERSION` (`apps/game/models.py`) whenever rules or initial state generation semantics change.
- Run `python manage.py verify_replay --all` and `tests/golden/` before finalizing rule changes.
- Keep event classification (`apps/replay/classify.py`) aligned with all `GameEventLog.event_type` values.

## DON'T
- Never alter historical `GameEventLog` rows (`append-only` invariant verified by `test_db_sql_tamper_detection_and_append_only`).
- Never change seed-derived RNG call order without regenerating golden snapshots and documenting the version bump.
