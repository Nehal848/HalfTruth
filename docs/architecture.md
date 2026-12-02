# HalfTruth / PARALLAX Architecture Overview

PARALLAX enforces asymmetric information isolation by routing every player mutation through a single transactional pipeline and broadcasting strictly separated payloads to per-role and judge channel groups.

---

## Channel Group Isolation

```text
Player Client (WS /ws/game/<code>/)
   │
   ▼  action JSON
GameConsumer._run_action ──► pipeline.process_action (select_for_update + rules.apply + GameEventLog.append)
   │                                       │
   │  ack (acting socket only)             ▼ transaction.on_commit
   ◄───────────────────────────────  broadcast.broadcast_state
                                           │
         ┌─────────────────────────────────┴──────────────────────────────────┐
         ▼ (1st: Player Groups First)                                         ▼ (2nd: Judge Group)
   game_<id>_hacker  ──► projector.project(..., "hacker")               game_<id>_judge
   game_<id>_analyst ──► projector.project(..., "analyst")                ├── judge.state (views, full, answer_key)
   game_<id>_agent   ──► projector.project(..., "agent")                  ├── judge.event (tag, t_ms, payload, result)
   game_<id>_coord*  ──► projector.project(..., "coordinator")            ├── game.clock  (remaining_ms, server_t)
   game_<id>         ──► anonymized team event + game.clock + game.end    └── game.end    (result, reason, version)
```

### Invariants Enforced by `apps/game/broadcast.py`
1. **Whitelist Projection for Players:** Player groups only receive `projector.project(world_state, role)`. Secrets (`secrets`, other roles' `hidden` slices, terminal output for non-hackers) never leave the server on player groups.
2. **Player-First Dispatch Ordering:** `broadcast_state` sends all player role updates and team events before preparing or emitting `judge.*` frames, ensuring spectator fan-out never delays player frames.
3. **Single Fan-Out for Spectators:** All connected judges for a room subscribe to `game_<id>_judge` (`SpectatorConsumer`), so Redis broadcasts once per message rather than looping per spectator in Python.

---

## Read-Only Spectator Guarantee

`SpectatorConsumer` (`ws/spectate/<room_code>/?token=<judge_token>`):
- Never mutates `GameSession`, `PlayerParticipant`, `GameEventLog`, or player presence keys (`halftruth:conn:*`).
- Only accepts `{"type": "ping"}` and `{"type": "sync"}` from clients.
- Any other inbound message increments a violation counter, replies `{"type": "error", "code": "read_only"}`, and closes with `4403` after 5 violations.
- Frontend templates under `templates/spectate/` render with `x-text` only (no `x-html`, no `.act()` client helpers, and no action forms).

---

## Telemetry & Metrics Measurement

| Component | Key / Store | Window |
|---|---|---|
| `GameConsumer` ack turnaround | `halftruth:metrics:<id>:ack_ms` | Last `METRICS_WINDOW_SIZE` (200) actions |
| `process_action` lock + rules + log | `halftruth:metrics:<id>:pipeline_ms` | Last `METRICS_WINDOW_SIZE` (200) actions |
| `broadcast_state` fan-out | `halftruth:metrics:<id>:broadcast_ms` | Last `METRICS_WINDOW_SIZE` (200) broadcasts |
| Spectator connection counter | `halftruth:spec:<id>` (30s TTL) | Refreshed on `ping`, capped at `JUDGE_MAX_SPECTATORS` (20) |
| Failed judge token throttle | `halftruth:judge_fail:<ip>` (300s TTL) | Capped at `JUDGE_FAILED_ATTEMPTS_LIMIT` (10) |
