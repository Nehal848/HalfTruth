---
title: "Single Transactional Action Pipeline"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: tests/test_pipeline_and_consumer.py, tests/test_system_rescue.py
source: apps/game/pipeline.py, apps/game/rules.py
---

# Action Pipeline

All game mutations enter through `apps/game/pipeline.py::process_action(session_id, participant_id, action, payload, client_seq)`.

## Invariants
1. **Atomic Row Lock:** `GameSession.objects.select_for_update()` serializes concurrent player moves per room.
2. **Server-Derived Role:** Role is read from the locked `PlayerParticipant` database row—never from WebSocket payload.
3. **Idempotent `client_seq`:** Duplicate `client_seq` values for a participant return the cached prior ack without re-running `rules.apply`.
4. **Pre-Action Environment Settlement:** `rules.prepare` advances 4P heat, vent cooldowns, and overheat lockouts to server `now_ms` before validating the player action.
5. **Wrong Moves Are Game State, Not Exceptions:** Failed puzzle/challenge attempts increment `strikes`, log `GameEventLog`, and return diagnostic feedback inside a committed transaction unless payload schema is invalid (`InvalidPayload` / `ActionError`).
6. **Commit-Triggered Broadcast:** `transaction.on_commit` dispatches `broadcast.broadcast_state` only after PostgreSQL commits `GameSession` + `GameEventLog`.
