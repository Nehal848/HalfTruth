# GP-01: Projection Whitelist

Everything a player or judge sees is built by a strict whitelist projector (`apps/game/projector.py`, `apps/game/rescue/projector.py`).

## DO
- Build every player WebSocket frame and HTML bootstrap via `projector.project(world_state, role)`.
- Strip `secrets`, `hidden`, `validation_rules`, `expected_*`, and `solution` before broadcasting.
- Derive judge views strictly via `projector.project_judge(...)` after player groups are sent.
- Run `tests/architecture/` whitelist checks and `tests/test_traffic_leak_audit.py` after adding any field.

## DON'T
- Never pass `session.world_state` into template context, JSON APIs, or WebSocket messages for players.
- Never leak `hacker` serials/terminal outputs to `analyst`, `agent`, or `coordinator`.
- Never trust a role name sent inside a client WebSocket payload.
