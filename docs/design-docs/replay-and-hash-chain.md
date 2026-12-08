---
title: "Replay & Hash Chain Verification"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_replay_unit.py, tests/golden/test_golden_baselines.py
source: apps/replay/engine.py, apps/game/models.py, apps/game/canonical.py
---

# Replay & Hash Chain

## Tamper-Evident `GameEventLog`
Each event row stores `seq`, `t_ms`, `event_type`, `actor_role`, `payload`, `prev_hash`, and `event_hash`, computed deterministically via `apps/game/canonical.py::canonical_json` + `sha256_hex`.

## Deterministic Fold (`apps/replay/engine.py::verify_replay`)
1. Verify contiguous `seq` (`1..N`) and unbroken `prev_hash -> event_hash` links.
2. Re-generate `initial_state` from `GameSession.seed` + mission config and compare against stored `session.initial_state` (`regeneration`).
3. Fold every event sequentially through pure `rules.prepare` / `rules.apply` using stored `t_ms` (no `timezone.now()`, no `random` globals).
4. Compare the folded terminal `world_state` against `GameSession.world_state` (`final_state == "match"`).
5. `python manage.py verify_replay --all --json` verifies all finished rooms (`WON`/`LOST`) and exits non-zero on any problem.
6. Whenever puzzle generation, rules, or state schemas change, bump `ENGINE_VERSION` in `apps/game/models.py` and keep historical replays verifiable.
