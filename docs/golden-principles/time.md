# GP-04: Server-Owned Clock

`GameSession.started_at` and `GameSession.expires_at` are the sole authorities for remaining time and timeouts.

## DO
- Compute `remaining_ms` on the server from `(expires_at - now)` and sync via `game.clock` and `state` frames.
- Enforce hint penalties (`HT_RESCUE_HINT_COST_S`) and coordinator bonuses (`override`, `rescue_support`) by adjusting `expires_at` atomically on the server.
- Let `run_supervisor` finalize expired `ACTIVE` sessions deterministically.

## DON'T
- Never let a client declare timeout, submit elapsed timestamps, or freeze the clock locally.
- Never run `time.sleep` loops or client-driven intervals as authoritative game timers.
