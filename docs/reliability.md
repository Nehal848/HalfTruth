# Reliability Engineering (`RELIABILITY.md`)

- **Concurrency Control:** `apps/game/pipeline.py` wraps every mutation in `transaction.atomic()` + `select_for_update()`.
- **Idempotency:** Duplicate `client_seq` submissions return cached ack responses without re-applying state mutations.
- **Background Reconciliation:** `run_supervisor` settles overdue timeouts, 4P thermal crossings, and abandoned rooms even when all clients disconnect.
- **Health Probes:** `/health` confirms ASGI process responsiveness; `/ready` verifies PostgreSQL and Redis round-trips.
- **Tamper-Evident Persistence:** Append-only `GameEventLog` SHA-256 hash chains verified offline and via `verify_replay --all`.
- **Coverage Gates:** [scripts/check_coverage_thresholds.py](../scripts/check_coverage_thresholds.py) enforces >=85% overall and >=90% on `pipeline.py`, `projector.py`, `replay/engine.py`, `validator.py`, and `environment.py`.
