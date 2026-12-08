# GP-11: Schema-Validated Content

All interactive challenge banks (`content/rescue/*.json`) and quiz content (`content/banks/`) must pass strict schema and answer-validation checks in CI.

## DO
- Define challenges under `content/rescue/<subject>.json` adhering to `apps/game/rescue/schemas.py` (`3` progressive hints, role clues for all roles, non-empty explanation, server `validation_rules`).
- Validate every challenge submission rule against `initial_data` options (`tests/test_system_rescue.py`).
- Label any generated or AI-assisted content clearly with `source` metadata.

## DON'T
- Never deploy unvalidated JSON banks or challenges whose `validation_rules` cannot be satisfied by UI controls.
- Never execute player-submitted code (`eval()` / `exec()` is strictly banned in `code_repair`).
