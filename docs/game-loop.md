# Game Loop, Server Clock & Supervisor (Phase 5)

HalfTruth separates **correctness** (enforced synchronously inside the action pipeline) from **liveness** (enforced by a stateless supervisor loop).

## Architecture & Sequence Flows

### 1. Normal Completion vs Pipeline-Detected Timeout

```mermaid
sequenceDiagram
    participant C as Client (Role)
    participant P as Action Pipeline (DB Lock)
    participant S as Redis / Channels
    C->>P: action(client_seq)
    P->>P: select_for_update() on GameSession
    alt now >= expires_at
        P->>P: end_game(LOST, "timeout")
        P-->>S: after_commit: state + clock(0) + end(timeout)
        P-->>C: error(time_expired)
    else solved == required
        P->>P: apply() -> end_game(WON, "completed", broadcast=false)
        P-->>S: after_commit: state + event + clock + end(completed)
        P-->>C: ack
    end
```

### 2. Supervisor Timeout, Abandonment & Restart Recovery

```mermaid
sequenceDiagram
    participant Sup as Supervisor (--once / loop)
    participant DB as PostgreSQL (skip_locked)
    participant R as Redis
    participant WS as Connected Clients
    Sup->>DB: select_for_update(skip_locked) ACTIVE where expires_at <= now
    DB-->>Sup: due sessions
    Sup->>DB: end_game(LOST, "timeout") [idempotent]
    Sup-->>WS: state + clock(0, server_t) + end("timeout")
    Sup->>DB: presence sweep (connected=True & last_seen < now - 25s)
    Sup->>DB: abandonment sweep (no connected & max last_seen < now - 120s)
    Sup->>R: SET halftruth:supervisor:heartbeat <epoch_ms> EX 10
```

## Idempotency & Concurrency Guarantees

- **`end_game(session_id, result, reason)`** acquires `select_for_update()` on the `GameSession` row and returns `False` immediately if `status != ACTIVE`. Multiple supervisors (or a concurrent late action + supervisor) produce **exactly one** `game_ended` `GameEventLog` entry and one `version` increment.
- **Supervisor batch locking** uses `select_for_update(skip_locked=True)`, allowing N stateless supervisor replicas to run simultaneously without leader election.
- **Presence tracking** stores a per-participant Redis counter `halftruth:conn:<participant_id>` (30 s TTL refreshed on 5 s `ping` frames) plus throttled `last_seen` DB updates (at most once every 10 s). Closing one tab leaves the counter > 0; a crashed worker's counter expires and the presence sweep reconciles `connected=False`.
- **Restart recovery:** On startup, `run_supervisor` runs all three sweeps immediately so games that expired while the stack was down transition cleanly to `LOST`.

## Settings Reference

| Setting | Default | Purpose |
|---|---|---|
| `SUPERVISOR_MAX_SLEEP_SECONDS` | `1.0` | Upper bound for adaptive sleep (`[0.05, min(max, env_sweep)]`) |
| `ENV_SWEEP_INTERVAL_MS` | `500` | Maximum interval between 4P environment overheat/lockout sweeps |
| `ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS` | `400` | Minimum interval between `set_power` actions per participant |
| `PRESENCE_STALE_SECONDS` | `25` | `last_seen` age before marking a participant disconnected |
| `GAME_ABANDON_SECONDS` | `120` | Idle disconnected window before ending game (`abandoned`) |
| `GAME_MAX_TOTAL_EXTENSION_SECONDS` | `120` | Cap for `extend_deadline()` and Dead-Man Override |
| `STRIKE_TIME_PENALTY_SECONDS` | `0` | Optional deadline reduction per strike (disabled at `0`) |

## Supervisor Environment Sweep (Phase 7)

- `GameSession.env_next_at` indexes the next predicted environment transition (exact overheat crossing `t*` or lockout expiration `lockout_until_ms`).
- Every `ENV_SWEEP_INTERVAL_MS` (500 ms), `run_environment_sweep()` selects `ACTIVE` sessions where `env_next_at <= now` using `select_for_update(skip_locked=True)` and calls `settle_environment(session_id)`:
  - Settles all overdue events chronologically via `environment.settle()`, logs `env_overheat` / `env_lockout_end` rows, ends the game (`LOST`, `strikes`) if `strikes >= max_strikes`, updates `env_next_at`, and broadcasts post-commit to players (number-free `event` summaries + `state`) and `game_<id>_judge`.
  - Strictly idempotent: concurrent supervisors or `--once` startup recovery settle any overdue events once.
- Inside `process_action()`, `rules.prepare(state, ctx)` runs after expiry and duplicate checks and immediately before `can_perform`, guaranteeing player actions never execute stale pre-overheat state even without the supervisor running.

## Environment Replay Contract (Implemented in Phase 8)

Implemented in [apps/replay/engine.py](file:///d:/HalfTruth/apps/replay/engine.py) (`replay`, `frame_state`, `verify_replay`):
1. Replay loads the immutable `GameSession.initial_state` snapshot saved once at `start_game` (or anchors `started_ms` from `environment.heat.at_ms`), avoiding breakage if generator weights evolve across `ENGINE_VERSION` releases. **No hidden state exists outside `world_state` and `GameEventLog`.**
2. Walk `GameEventLog` rows ordered by `(at_ms, seq)` (propagating prior known time for legacy null rows):
   - For every event (`INPUT` / `DERIVED` / `RECORDED`), call `rules.prepare(state, ActionContext(now_ms=started_ms + at_ms, ...))` so analytical overheats and lockout ends apply at their exact `at_ms`.
   - `DERIVED` rows (`env_overheat`, `env_lockout_end`) are matched against `rules.prepare` outputs as multisets of `(action_type, at_ms)`.
   - `INPUT` rows run `rules.can_perform`, `rules.validate_payload`, and `rules.apply` followed by post-action `rules.prepare` to capture action-heat overheats.
   - `RECORDED` rows update `deadline_segments` (`deadline_extended`, `deadline_shortened`) and conclude on `game_ended`.
3. [events.py](file:///d:/HalfTruth/apps/game/events.py) (`derive_event_tag`, `serialize_judge_event`) and [broadcast.py](file:///d:/HalfTruth/apps/game/broadcast.py) (`build_answer_key`) are reused directly by `apps/replay`. See [replay.md](file:///d:/HalfTruth/docs/replay.md).

## Operational Notes

- Running multiple supervisors is safe and horizontal.
- If **no supervisor** is running:
  - `/health` reports `{"status": "degraded", ..., "supervisor": "missing" | "stale"}` with HTTP `200`.
  - Games remain playable and still enforce `expires_at` correctly whenever any player sends an action (`time_expired`).
