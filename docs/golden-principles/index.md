# Golden Principles

Short, single-concern DO / DON'T engineering rules for HalfTruth. Each rule maps directly to mechanical checks in `tests/architecture/`, `tests/golden/`, and `tests/test_security_static.py`.

1. [Projection Whitelist](projection.md) — Never expose raw `world_state` or hidden secrets
2. [Single Action Pipeline](pipeline.md) — Route every mutation through `apps/game/pipeline.py`
3. [Pure Determinism](determinism.md) — Keep L1 domain functions pure with injected RNG & time
4. [Server-Owned Clock](time.md) — `expires_at` is authoritative; clients only display
5. [Idempotency (`client_seq`)](idempotency.md) — Deduplicate every player command
6. [Escaping & CSP](escaping.md) — Escape all user text (`x-text`, no `|safe` / `x-html`)
7. [Shared Error Codes](errors.md) — Use typed errors; wrong game guesses are state transitions
8. [Testing Discipline](testing.md) — Behaviour changes ship with deterministic offline tests
9. [Replay Compatibility](replay-compat.md) — Bump `ENGINE_VERSION` when rules/state change
10. [Structured Redacted Logging](logging.md) — Structured JSON, no secrets or PII beyond nickname
11. [Schema-Validated Content](content.md) — Validate `content/` banks and label generated data
