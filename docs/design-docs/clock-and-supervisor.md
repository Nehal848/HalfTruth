---
title: "Server Clock & Supervisor Sweeps"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_environment_and_4p.py, tests/test_phase5_loop_and_supervisor.py
source: apps/game/environment.py, apps/game/management/commands/run_supervisor.py, apps/game/services.py
---

# Clock & Supervisor Architecture

## Single Clock Authority
- `GameSession.started_at` and `GameSession.expires_at` store the authoritative UTC timestamps.
- Remaining time (`remaining_ms`) is computed from `(expires_at - now)` on the server; client timers only interpolate between `game.clock` / `state` updates.
- Coordinator `override` and `rescue_support(kind="stabilize")` extend `expires_at` (`bonus_s`), while hints in System Rescue shorten `expires_at` by `HT_RESCUE_HINT_COST_S[difficulty]`.

## Background Supervisor (`python manage.py run_supervisor`)
- Sweeps `ACTIVE` sessions periodically for:
  - Countdown expiry (`now >= expires_at` -> finalize `LOST` / `timeout`).
  - 4P thermal overheat crossings & vent state transitions (`settle_environment`).
  - Disconnected / abandoned room cleanup.
- Logs deterministic synthetic events (`env_overheat`, `timeout`, `vent_*`) into `GameEventLog` using `at_ms` timestamps so replay reproduces the exact clock trajectory without wall-clock jitter.
