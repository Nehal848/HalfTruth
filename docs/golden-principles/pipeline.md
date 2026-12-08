# GP-02: Single Action Pipeline

All game mutations run through one locked transaction in `apps/game/pipeline.py::process_action`.

## DO
- Lock the `GameSession` row with `select_for_update()` inside `transaction.atomic()`.
- Execute steps in order: participant lookup -> `client_seq` dedupe -> `rules.prepare` -> status check -> `rules.apply` -> `GameEventLog.append` -> `transaction.on_commit(broadcast_state)`.
- Register every new action in `apps/game/rules.py` and puzzle plugin registries with allowed roles and payload validation.

## DON'T
- Never mutate `session.world_state` inside a view, WebSocket consumer, or `run_supervisor` bypass without locking and logging.
- Never broadcast WebSocket updates before `transaction.commit()` succeeds.
