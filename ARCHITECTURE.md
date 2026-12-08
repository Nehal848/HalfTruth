# HalfTruth Architecture

HalfTruth is an asymmetric real-time multiplayer escape-room and educational mission engine built on Python 3.12, Django 5.2 (ASGI), Daphne 4.2, Django Channels 4.3, Redis, and PostgreSQL. Each role receives only a strict server-projected slice of `world_state` over isolated WebSocket channel groups; no single player can win alone.

## Component Topology

```text
Browsers (Hacker / Analyst / Field Agent / Coordinator / Judge)
   │  HTTP + WS (/ws/game/<code>/, /ws/lobby/<code>/, /ws/spectate/<code>/)
   ▼
Daphne ASGI + Django Channels
   ├── L4 Delivery: views, WebSocket consumers, templates, static/js
   ├── L3 Features: apps/lobby, apps/spectate, apps/replay, apps/demo services
   ├── L2 Services: apps/game/pipeline.py, models, broadcast, supervisor
   └── L1 Domain (pure): puzzles/, rescue/, rules.py, projector.py, environment.py, replay/engine.py
          │                                       │
          ▼ Transactional Lock + Event Hash       ▼ Per-Role & Judge Channel Groups
     PostgreSQL (GameSession, GameEventLog)     Redis (Channels, Presence, Metrics, Rate Limits)
```

## Layer Hierarchy

| Layer | Modules | May Import | Forbidden |
|---|---|---|---|
| **L0 Foundation** | `config/settings/*`, `apps/core/` (`logging`, `ratelimit`, `ws`, `middleware`, `prom_metrics`) | Stdlib, third-party, Django settings | Other `apps.*` |
| **L1 Domain (Pure)** | `apps/game/puzzles/`, `apps/game/rescue/`, `apps/game/{rules,validator,environment,sequence,canonical,projector}.py`, `apps/replay/{engine,classify}.py` | L0 (`config.settings`), stdlib | `django.db`, `channels`, `redis`, `django.http`, `apps.lobby`, `apps.spectate`, wall-clock calls |
| **L2 Services** | `apps/game/{pipeline,broadcast,generator,services,models,bot}.py`, `apps/game/management/commands/run_supervisor.py` | L0, L1 | Views, consumers, templates |
| **L3 Features** | `apps/lobby/services.py`, `apps/spectate/security.py`, `apps/replay/services.py`, `apps/demo/` | L0–L2 | Cross-app internal imports (use `services.py` facades) |
| **L4 Delivery** | `*/views.py`, `*/consumers.py`, `*/urls.py`, `templates/`, `static/js/` | L0–L3 | Direct player projection bypass / reading secrets from `world_state` |

See [docs/architecture/LAYERS.md](docs/architecture/LAYERS.md) for enforcement rules and ratchet baseline.

## Action Pipeline (10 Steps in `apps/game/pipeline.py`)

1. Acquire `transaction.atomic()` and row lock (`GameSession.objects.select_for_update()`).
2. Load acting `PlayerParticipant` and verify role + membership (never trust client-submitted role).
3. Deduplicate on `client_seq` (idempotent ack return on retry).
4. Resolve server clock (`now = timezone.now()`, `expires_at` authority).
5. Run `rules.prepare(state, ctx)` (settle 4P thermal heat, vents, overheat lockouts before action check).
6. Check `status == ACTIVE` and terminal outcomes (expiry / max strikes -> finalize if triggered).
7. Validate action permissions and payload (`rules.apply(role, action, payload, state, ctx=ctx)`).
8. Handle hint time penalties (`hint_cost_s`) or support clock bonuses (`bonus_s`), recompute `check_outcome`, update `version`.
9. Append hash-chained `GameEventLog` row (`prev_hash -> event_hash`) and persist `GameSession`.
10. Register `transaction.on_commit(...)` to trigger `broadcast.broadcast_state` (player groups first, judge group second).

## Core Invariants

- **Strict Whitelist Projection:** Player groups receive only `projector.project(world_state, role)` ([docs/design-docs/projection-and-secrets.md](docs/design-docs/projection-and-secrets.md)).
- **Determinism:** Given `seed` + ordered `GameEventLog`, pure domain replay reconstructs identical state hashes ([docs/design-docs/replay-and-hash-chain.md](docs/design-docs/replay-and-hash-chain.md)).
- **Server-Owned Clock:** `expires_at` drives all timeouts; clients only render countdowns ([docs/design-docs/clock-and-supervisor.md](docs/design-docs/clock-and-supervisor.md)).
- **Idempotency & Concurrency:** Per-player monotonic `client_seq` deduplication + DB row lock ([docs/design-docs/action-pipeline.md](docs/design-docs/action-pipeline.md)).
