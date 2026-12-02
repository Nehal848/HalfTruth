# HalfTruth Reliability & Failure Recovery (`T8`, `T10`)

## 1. PostgreSQL Safeguards
- **Timeouts:** Under PostgreSQL, `DATABASES["default"]["OPTIONS"]["options"]` enforces `-c lock_timeout=2000 -c statement_timeout=5000`.
- **Connection Pooling & Health:** `CONN_MAX_AGE = 60` and `CONN_HEALTH_CHECKS = True` detect and transparently recycle stale database connections after DB restarts.
- **Lock Contention Handling:** `process_action` (`apps/game/pipeline.py`) catches lock/statement timeouts (`55P03` / `57014`), rolls back the atomic transaction cleanly, logs a warning, and raises `ActionError("internal", "Server busy — please try again.", feedback={"retry": True})`. The frontend re-enables busy controls and renders a retry toast.
- **Async Safety:** `DJANGO_ALLOW_ASYNC_UNSAFE` is strictly unset/false in runtime and test suites (`tests/conftest.py`).

### Query Indexes (`0005_phase9_indexes`)
Composite indexes cover every hot sweep and WS lookup:
- `idx_session_status_expires` (`GameSession(status, expires_at)`)
- `idx_session_status_envnext` (`GameSession(status, env_next_at)`)
- `idx_part_conn_lastseen` (`PlayerParticipant(connected, last_seen)`)
- `idx_part_session_role` (`PlayerParticipant(session, role)`)
- `idx_event_session_seq_desc` (`GameEventLog(session, -seq)`)

Verify index usage on PostgreSQL via `python scripts/explain_hot_queries.py`.

## 2. Redis Outage & WebSocket Backpressure
- **Connection Reuse:** `apps/game/presence.get_redis_pool()` caches keyed `redis.ConnectionPool` instances with `retry_on_timeout=True` and `health_check_interval=15`.
- **Fail-Safe Connect / Broadcast:**
  - WebSocket consumers close cleanly with `1011` if `RedisChannelLayer` cannot ping Redis during handshake.
  - Post-commit `group_send` calls in `apps/game/broadcast.py` and `apps/lobby/services.py` wrap transient Redis failures cleanly without rolling back or crashing `process_action` / `end_game`.
- **Bounded Outbound Queues:** `HardenedWebSocketConsumer` buffers up to `100` frames or `1 MB` per socket. Overflow emits a final `{"type": "error", "code": "slow_consumer"}` and closes `4408` (clients auto-reconnect and `sync`).
- **Graceful Shutdown:** ASGI `GracefulLifespanMiddleware` flushes pending ack frames and closes active sockets with `1012` on shutdown.

## 3. Probes & Multi-Supervisor Safety
- `GET /health`: Liveness + degraded check (`db`, `redis`, `supervisor` heartbeat freshness).
- `GET /ready`: Strict readiness gate checking DB connectivity, zero unapplied migrations (`MigrationExecutor`), and Redis `PING` (returns `503` if any check fails).
- **Supervisor:** Multiple replicas run safely in parallel using `select_for_update(skip_locked=True)` on expiry, environment, and abandonment batches.

## 4. Chaos Verification Suite
`tests/chaos/test_chaos.py` (`pytest -m chaos`) covers 5 Docker Compose fault-injection tests:
1. Kill `supervisor` mid-game past `expires_at` -> restart -> verifies `LOST(timeout)` + `verify_replay`.
2. Kill `web` while sockets live -> restart -> clients reconnect, `sync`, and finish cleanly.
3. Restart `redis` -> `/ready` recovers, actions and broadcasts resume cleanly.
4. Restart `db` -> `CONN_HEALTH_CHECKS` reconnects cleanly and actions resume.
5. Concurrent duplicate supervisor invocations -> contiguous `GameEventLog.seq` with zero collisions.
