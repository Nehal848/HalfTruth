# HalfTruth: Implementation Plan

> Asymmetric real-time multiplayer escape-room engine
> Stack: Django 5 (ASGI) · Django Channels · Daphne · Redis · PostgreSQL · Tailwind CSS · Alpine.js

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Scope and Priorities](#2-scope-and-priorities)
3. [Architecture Summary](#3-architecture-summary)
4. [Repository Structure](#4-repository-structure)
5. [Core Contracts (Decide Early)](#5-core-contracts-decide-early)
6. [Phase 0: Foundations](#phase-0-foundations)
7. [Phase 1: Data Model and Room Lifecycle](#phase-1-data-model-and-room-lifecycle)
8. [Phase 2: Realtime Core](#phase-2-realtime-core)
9. [Phase 3: Puzzle Engine](#phase-3-puzzle-engine)
10. [Phase 4: Role Interfaces (Frontend)](#phase-4-role-interfaces-frontend)
11. [Phase 5: Game Loop and Server Clock](#phase-5-game-loop-and-server-clock)
12. [Phase 6: Spectator / Judge Mode](#phase-6-spectator--judge-mode)
13. [Phase 7: Coordinator Role and 4-Player Mode](#phase-7-coordinator-role-and-4-player-mode)
14. [Phase 8: Forensic Replay](#phase-8-forensic-replay)
15. [Phase 9: Hardening and Testing](#phase-9-hardening-and-testing)
16. [Phase 10: Deployment, Demo and Documentation](#phase-10-deployment-demo-and-documentation)
17. [Timeline Summary](#timeline-summary)
18. [Team Split](#team-split)
19. [Risk Register](#risk-register)
20. [Definition of Done](#definition-of-done)
21. [Appendix: Reference Snippets](#appendix-reference-snippets)

---

## 1. Project Overview

**HalfTruth** splits one live game session into 3 or 4 different perspectives (Hacker, Analyst, Field Agent, Coordinator). No single player holds enough information to solve a puzzle alone, so the team has to communicate under a server-enforced countdown.

**Differentiators**

| Feature | Why it matters |
|---|---|
| Asymmetric state projection | The server never sends raw state. Each role receives only its own whitelisted view. |
| Server-authoritative clock | The timer cannot be tampered with or desynced on refresh. |
| Procedural, seeded puzzles | Infinite replayability, and the same seed always reproduces the same game (needed for replay). |
| Judge spectator "God View" | Live 4-pane view plus event feed and latency metrics, built for demos. |
| Forensic replay | Deterministic rebuild of a finished match from the event log. |
| Zero install | Runs entirely in the browser. |

---

## 2. Scope and Priorities

| Tier | Features |
|---|---|
| **Must have (MVP)** | Room create/join, 3P mode, role claim, 2 puzzle types (wires and cipher/OTP), role-based projection, server clock, strikes, win/lose |
| **Should have** | Spectator dashboard, reconnection and role reclaim, load-test numbers, clean README, deployment |
| **Nice to have** | 4P mode with Coordinator, forensic replay, sound and visual polish |
| **Roadmap only (do not build)** | WebRTC voice, no-code scenario builder, enterprise incident drills |

**Rule:** do not start a lower tier until the tier above it works end to end.

---

## 3. Architecture Summary

```
Browsers (Hacker | Analyst | Agent | Coordinator | Judge)
        │  HTTP (lobby, pages)      │  WebSocket (game, spectate)
        ▼                           ▼
 Nginx / Daphne (ASGI)  ──►  Django Channels consumers
                                    │
              ┌─────────────────────┼─────────────────────┐
              ▼                     ▼                     ▼
        Rules validator      State projector       Procedural generator
              │                     │                     │
              └──────────┬──────────┴─────────────────────┘
                         ▼
     PostgreSQL (GameSession · PlayerParticipant · GameEventLog)
                         ▲
     Redis (channel layer: group broadcast, optional clock guard)
```

**Concurrency decision:** use PostgreSQL `transaction.atomic()` + `select_for_update()` on the `GameSession` row as the primary control. Use Redis only for the channel layer and, if needed, a single-runner guard for the clock task. Do not claim both as concurrency control unless each has a distinct, justified job.

---

## 4. Repository Structure

```
HalfTruth/
├── config/
│   ├── settings/
│   │   ├── base.py
│   │   ├── dev.py
│   │   └── prod.py
│   ├── asgi.py
│   ├── routing.py
│   └── urls.py
├── apps/
│   ├── core/            # base templates, utils, middleware, health endpoint
│   ├── lobby/           # create/join, role claim, lobby consumer
│   ├── game/
│   │   ├── models.py
│   │   ├── generator.py     # seeded puzzle generation
│   │   ├── rules.py         # pure validation and state transitions
│   │   ├── projector.py     # per-role state views
│   │   ├── pipeline.py      # single action-processing function
│   │   ├── clock.py         # expiry task and tick logic
│   │   ├── consumers.py
│   │   └── puzzles/         # one module per puzzle type (registry)
│   └── spectate/        # judge dashboard, replay
├── static/              # js (ws.js, role components), css, audio
├── templates/
├── tests/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```

---

## 5. Core Contracts (Decide Early)

Agree on these in Phase 0-2. Everything else can then be built in parallel.

### 5.1 WebSocket message protocol

**Client → Server**

```json
{"type": "action", "action": "cut_wire", "payload": {"wire_id": 3}, "client_seq": 12}
{"type": "ping", "t": 1735000000000}
```

**Server → Client**

```json
{"type": "state", "version": 41, "state": { "...role view..." }}
{"type": "event", "kind": "wire_cut", "by": "agent", "feedback": {"correct": false}}
{"type": "clock", "remaining_ms": 183000}
{"type": "error", "code": "not_allowed", "msg": "Role cannot perform this action"}
{"type": "pong", "t": 1735000000000}
{"type": "end", "result": "WON", "summary": {}}
```

**Rules**

- The role is determined by the server from the authenticated session, never from the message.
- `client_seq` is used for idempotency (ignore duplicates).
- Every state message carries `version`, and the client discards anything older than what it already has.
- Maximum message size and per-participant rate limit are enforced server-side.

### 5.2 `world_state` schema (example)

```json
{
  "seed": 918273,
  "puzzles": {
    "wires": {"layout": [], "solution": [], "status": "pending"},
    "otp":   {"cipher": "", "key": 0, "answer": "", "status": "pending"}
  },
  "secrets": {"serial": "KX-4821"},
  "controls": {"leds": {}, "switches": {}, "keypad": ""},
  "power": {"comms": 50, "vault": 50},
  "heat": 10,
  "strikes": 0,
  "max_strikes": 3,
  "progress": {"solved": 0, "required": 2}
}
```

### 5.3 Projection whitelist (example)

| Role | Receives | Never receives |
|---|---|---|
| Hacker | cipher hex feed, serial, OTP hints, own terminal log | wire solution, rulebook, power grid |
| Analyst | rulebook tables, decryption matrix, checksum formulas | serial, cipher text, controls |
| Agent | wires, LEDs, switches, keypad, strikes, progress | solutions, rulebook, serial |
| Coordinator | power grid, heat, vent state, override state | puzzle internals |
| Judge | all of the above, plus raw state and full event log | n/a (read-only) |

---

## Phase 0: Foundations

**Goal:** a running skeleton every teammate can start in one command.

### Tasks

- [ ] Create repo, branch strategy (`main`, `dev`, feature branches), PR template.
- [ ] Create project and apps per section 4.
- [ ] Split settings into `base`, `dev` and `prod`.
- [ ] Add `daphne` as the **first** entry in `INSTALLED_APPS`; set `ASGI_APPLICATION`.
- [ ] Configure `CHANNEL_LAYERS` with `channels_redis`.
- [ ] Configure `DATABASES` for PostgreSQL from environment variables.
- [ ] Write `docker-compose.yml` with **postgres**, **redis** and **web** services.
- [ ] Add `.env.example` and load config with `django-environ` or `python-decouple`.
- [ ] Add linting and formatting (ruff, black) and pre-commit hooks.
- [ ] Add pytest, pytest-django, pytest-asyncio.
- [ ] Add a GitHub Actions workflow: lint, then tests with Postgres and Redis services.
- [ ] Create `base.html` with Tailwind (CDN first; a build step is optional later) and Alpine.js.
- [ ] Add a trivial WebSocket echo consumer to confirm Channels works end to end.

### Acceptance criteria

- `docker compose up` starts all services.
- A hello page loads and the WebSocket echo works in the browser.
- CI is green on an empty test suite.

---

## Phase 1: Data Model and Room Lifecycle

**Goal:** players can create a room, join, claim roles and start a game.

### 1.1 Models

**`GameSession`**

| Field | Type | Notes |
|---|---|---|
| `id` | UUID (PK) | |
| `room_code` | CharField(6), unique, indexed | Alphabet without ambiguous characters (no 0/O, 1/I/L) |
| `mode` | choices `3P` / `4P` | |
| `status` | choices `WAITING` / `ACTIVE` / `WON` / `LOST` | |
| `seed` | BigInteger | Drives deterministic generation |
| `world_state` | JSONField | |
| `version` | PositiveInteger | Incremented on every state change |
| `host_session_key` | CharField | Identifies the host |
| `judge_token` | CharField, unique | Required for spectator access |
| `created_at`, `started_at`, `expires_at`, `ended_at` | DateTime | `expires_at` is the clock's source of truth |

**`PlayerParticipant`**

| Field | Type | Notes |
|---|---|---|
| `session` | FK `GameSession` | |
| `session_key` | CharField | Guest identity |
| `nickname` | CharField | |
| `role` | choices (nullable until claimed) | |
| `ready` | Boolean | |
| `connected` | Boolean | |
| `last_seen` | DateTime | |

Constraints: unique `(session, role)` where role is not null; unique `(session, session_key)`.

**`GameEventLog`** (append-only)

| Field | Type | Notes |
|---|---|---|
| `session` | FK | |
| `seq` | PositiveInteger | Monotonic per session |
| `role` | CharField | |
| `action_type` | CharField | |
| `payload` | JSONField | |
| `result` | JSONField | Outcome and feedback |
| `created_at` | DateTime | |

Indexes: `(session, seq)` unique, `(session, role)`, `room_code`.
Never update or delete log rows (override `save` and `delete` or use a DB rule for enforcement).

### 1.2 Views and templates

- [ ] Landing page: **Create room** (choose 3P or 4P and nickname) and **Join by code**.
- [ ] Room-code generator with collision retry.
- [ ] Ensure a Django session exists on first visit (`request.session.create()`).
- [ ] Lobby page `/room/<code>/` showing role slots, who holds each, and ready toggles.
- [ ] Role claim endpoint: atomic (use a transaction and rely on the unique constraint), returns a clear error if taken.
- [ ] Start endpoint (host only): requires all roles for the mode to be filled and ready.
  - Sets `status=ACTIVE`, generates the puzzle from `seed`, sets `started_at` and `expires_at`.
- [ ] Judge link generation on the room page (host sees `/spectate/<code>/?token=...`).

### 1.3 Lobby realtime

- [ ] `LobbyConsumer` at `ws/lobby/<code>/` broadcasts role claims, readiness and start.
- [ ] Polling fallback is acceptable at first and can be replaced by the consumer.

### Acceptance criteria

- Create a room, join from 3 browsers, claim distinct roles, start the game.
- Two simultaneous claims of the same role: exactly one succeeds.
- Migrations apply cleanly on an empty database.

---

## Phase 2: Realtime Core

**Goal:** authenticated WebSocket play with per-role projected state and safe concurrent actions.

### 2.1 Consumers

- [ ] `GameConsumer` at `ws/game/<code>/`
  - **connect:** verify the participant by `session_key`, then add to group `game_<id>` and private group `game_<id>_<role>`; mark `connected`; send an initial full `state` snapshot and `clock`.
  - **receive:** validate JSON, size and rate limit, then call the pipeline.
  - **disconnect:** mark `connected=False`, update `last_seen`, notify the team.
- [ ] Group design: broadcast to **per-role groups** with already-projected payloads, so no client receives another role's data.
- [ ] WebSocket origin validation (`AllowedHostsOriginValidator`) and `AuthMiddlewareStack`/session middleware.

### 2.2 Action pipeline (`pipeline.py`): single entry point

```
process_action(session_id, participant, action, payload, client_seq)
  1. Authenticate role from participant (never trust the client)
  2. Reject duplicate client_seq (idempotency)
  3. with transaction.atomic():
       session = GameSession.objects.select_for_update().get(id=...)
       a. Reject if status != ACTIVE or now >= expires_at (and mark LOST if expired)
       b. rules.can_perform(role, action, state) → else error
       c. new_state, feedback = rules.apply(action, payload, state)
       d. session.world_state = new_state; session.version += 1
       e. append GameEventLog (seq = next)
       f. outcome = rules.check_outcome(new_state) → set WON/LOST, ended_at
       g. session.save()
  4. After commit: for each role, projector.project(new_state, role) → send to role group
  5. Send events to the group and spectators
```

### 2.3 State projector (`projector.py`)

- [ ] One pure function per role: `project(world_state, role) -> dict`.
- [ ] **Whitelist** fields; anything not listed is omitted.
- [ ] Judge projection returns full state plus recent events.
- [ ] Unit tests assert that no role's output contains another role's secrets (search serialized JSON for known secret values).

### Acceptance criteria

- Two browsers connected to the same session receive different state JSON.
- A test firing 20 simultaneous actions at one session leaves consistent `version` and log `seq` with no gaps or duplicates.
- A player without a valid role is rejected at connect.

---

## Phase 3: Puzzle Engine

**Goal:** seeded, solvable, genuinely cooperative puzzles.

### 3.1 Design principles

- Deterministic: `generate(seed, mode) -> world_state` uses a local `random.Random(seed)`, never global randomness.
- Every puzzle must require **at least two roles' information**.
- Puzzles are plug-in modules registered in a registry, so new types need no engine changes.

### 3.2 Puzzle module interface

```python
class Puzzle:
    key: str
    def generate(self, rng, mode) -> dict: ...          # puzzle state + secrets
    def projections(self) -> dict: ...                  # which fields each role may see
    def can_perform(self, role, action, state) -> bool: ...
    def apply(self, action, payload, state) -> tuple[dict, dict]: ...   # (new_state, feedback)
    def is_solved(self, state) -> bool: ...
    def solve(self, state) -> list: ...                 # reference solver, used by validator and tests
```

### 3.3 MVP puzzles

**A. Wire module**

- Generate N wires with colours and positions, plus a serial number.
- Rulebook (Analyst) has conditional rules based on serial properties (for example last digit parity, vowel presence) and wire colours/counts.
- Hacker sees the serial; Agent sees the wires; Analyst sees the rules.
- Correct cut sequence follows from combining all three. Wrong cut = strike.

**B. Cipher and OTP module**

- Hacker sees encrypted hex feed; Analyst holds the key derivation (shift or XOR key table) and checksum formula; Agent enters the final OTP on the keypad.
- Wrong OTP = strike, with an attempts limit.

### 3.4 Solvability validator

- [ ] After generation, run `solve()` with full state and confirm a valid solution exists.
- [ ] Run a **single-role information check**: confirm the answer cannot be derived from any one role's projection alone.
- [ ] If either check fails, regenerate with `seed + 1` (record the final seed).
- [ ] Add difficulty parameters (wire count, rule count, time limit) selected by room setting.

### 3.5 `rules.py` global behaviour

- Strike handling, max strikes, time penalty for mistakes.
- `check_outcome`: WON when `progress.solved >= required`; LOST when strikes exhausted or heat overflow (4P).

### Acceptance criteria

- 1,000 random seeds all pass the validator.
- A scripted test plays a full win using all roles' projections and fails when given only one role's.
- Same seed always produces identical state.

---

## Phase 4: Role Interfaces (Frontend)

**Goal:** a fully playable 3-player game through the browser. Runs in parallel with Phase 3 once the protocol is fixed.

### 4.1 Shared client module (`ws.js`)

- [ ] Connect with exponential backoff and jitter.
- [ ] On reconnect, receive a full snapshot (server sends it on connect), and show a "reconnecting" banner meanwhile.
- [ ] Alpine store with `state`, `version`, `remaining_ms`, `events`, `connected`, `error`.
- [ ] Ignore stale states (`version` lower than current).
- [ ] Action helper that attaches an incrementing `client_seq`, disables the control while in flight, and surfaces errors as toasts.
- [ ] Periodic ping/pong for latency measurement.

### 4.2 Common HUD component

- Countdown timer (server `remaining_ms`, corrected on every clock message, locally interpolated between messages).
- Strike indicators, module progress, connected teammates, short event feed.
- End screen for WON/LOST with a summary.

### 4.3 Role views

| Role | Interface | Key elements |
|---|---|---|
| Hacker | CLI terminal | Monospace scrolling log, command input (`ping`, `diag`, `scan`), hex feed, serial |
| Analyst | Blueprint page | Rule tables, decryption matrix, checksum formulas, local notes scratchpad |
| Field Agent | Hardware deck | SVG/CSS wires with click-to-cut and a confirm step, LEDs, switches, numeric keypad |
| Coordinator (4P) | Radar/power console | Power sliders, thermal gauge, vent toggles, hold-to-confirm Dead-Man Override |

### 4.4 Polish and accessibility

- [ ] Responsive layouts (tablet minimum; phones for Analyst and Hacker).
- [ ] Sound effects (muted by default, toggle), screen flash on strike.
- [ ] Keyboard-accessible controls; colour-blind-safe wire patterns (stripes or labels, not colour only).
- [ ] Typographic and theme consistency across roles (distinct palette per role helps players orient).

### Acceptance criteria

- Three people in three windows can complete a game start to finish.
- Refreshing any window restores its view with the correct current state and time.

---

## Phase 5: Game Loop and Server Clock

**Goal:** a trustworthy timer and clean game termination.

### Tasks

- [ ] `expires_at` is the only source of truth. Clients get `remaining_ms` every 1-2 seconds and on every state change.
- [ ] **Expiry enforcement (two layers):**
  1. The pipeline rejects any action after `expires_at` and marks the game LOST.
  2. A per-session asyncio task sleeps until `expires_at` and then ends the game and broadcasts the result. Guard so only one task runs per session (in-process registry, plus a Redis key if running multiple workers).
- [ ] Correctness must not depend on the background task, since the pipeline check covers a missed task.
- [ ] **Heat/power tick (4P):** compute heat from timestamps and power settings deterministically (`heat = f(elapsed, power, vents)`), so a restart does not break state.
- [ ] End-of-game handling: set final status, freeze actions, broadcast `end`, persist `ended_at`.
- [ ] Cleanup management command (and cron/scheduled task) to expire abandoned WAITING rooms and stale ACTIVE sessions.
- [ ] Decide disconnect policy: game continues, with a visible "player disconnected" notice and a reclaim window.

### Acceptance criteria

- Refreshing the browser never changes the remaining time.
- A game ends exactly at expiry, even if no one is sending actions.
- Restarting the server mid-game leaves the session recoverable.

---

## Phase 6: Spectator / Judge Mode

**Goal:** an impressive, safe live dashboard for judges.

### Tasks

- [ ] `SpectatorConsumer` at `ws/spectate/<code>/?token=<judge_token>` (read-only; rejects any `action`).
- [ ] Validate `judge_token` on connect; no token means no access.
- [ ] 2x2 grid showing each role's projected view, using the **same** projector functions players use.
- [ ] "God View" panel with the full raw state.
- [ ] Live event feed from `GameEventLog` (new events pushed over the socket).
- [ ] Metrics strip: round-trip latency (ping/pong from the judge's browser), connected participants, Redis health, current version, time remaining.
- [ ] Multiple spectators supported (a separate group; no effect on player performance).

### Acceptance criteria

- A judge opens the link and sees a live game with events appearing within about a second.
- A user without the token cannot connect.

---

## Phase 7: Coordinator Role and 4-Player Mode

**Goal:** make the 4th role necessary, not decorative.

### Mechanics (define concretely)

| Mechanic | Rule |
|---|---|
| Power budget | `comms + vault = 100`. The Agent's wire and OTP actions need minimum power on the relevant subsystem (for example the vault needs 40+ to accept a final OTP). |
| Heat | Rises with total player activity and with vault power; cooled by vents. Overheat triggers a strike and a short lockout. |
| Dead-Man Override | Hold-to-confirm, one use. Grants a time bonus, causes a heat spike. |
| Dependencies | The generator adds 4P-only constraints (for example the Hacker's terminal pings need comms power; the Agent's OTP entry needs vault power). |

### Tasks

- [ ] Extend world state, rules, projector and generator for 4P.
- [ ] Coordinator UI (sliders, gauge, vents, override).
- [ ] Rebalance difficulty and timer for 4P.
- [ ] Update the solvability validator to include power/heat constraints.

### Acceptance criteria

- A 4P game cannot be won without the Coordinator doing their job.
- 3P mode is unaffected.

---

## Phase 8: Forensic Replay

**Goal:** a deterministic post-game timeline.

### Tasks

- [ ] `/replay/<code>/` loads `GameEventLog` ordered by `seq`.
- [ ] Rebuild state by applying actions to the generated initial state from `seed` (this demonstrates determinism and log completeness).
- [ ] Timeline scrubber, play/pause, speed control, role-view switching.
- [ ] Highlight key moments (strikes, solves, near-miss, override).
- [ ] Post-game summary: per-role action counts, time per puzzle, mistakes, communication gaps (long idle periods).
- [ ] Access control: replay available to participants and to the judge token.

### Acceptance criteria

- Replayed final state matches the stored final `world_state` for every finished test game.

---

## Phase 9: Hardening and Testing

### 9.1 Security

- [ ] CSRF on all HTTP forms and POST endpoints.
- [ ] WebSocket origin validation; reject unknown origins.
- [ ] Payload size limit and per-participant rate limit (for example 10 actions per second).
- [ ] Strict server-side validation of every action field; never trust role, version or sequence from the client.
- [ ] Judge token is unguessable (`secrets.token_urlsafe`).
- [ ] Production settings: `DEBUG=False`, secure cookies, HSTS, `ALLOWED_HOSTS`, secrets from environment.
- [ ] Verify no secrets in browser DevTools for any role (manual and automated check).

### 9.2 Test matrix

| Layer | What to test |
|---|---|
| Unit | Generator determinism, rules, projector no-leak, solver, clock arithmetic |
| Integration | Channels `WebsocketCommunicator`: connect, auth rejection, action, broadcast, reconnect |
| Concurrency | Simultaneous actions and simultaneous role claims leave consistent state |
| Replay | Replayed state equals live final state |
| Load | About 20 concurrent sessions (Locust or a custom async script); record p50/p95 latency |
| Manual | Full 3P and 4P playthroughs; refresh and disconnect scenarios; mobile layout |

### 9.3 Reliability and observability

- [ ] Reconnect and role reclaim by `session_key`, with a snapshot resend.
- [ ] Idempotent actions via `client_seq`.
- [ ] Structured logging, `/health` endpoint (DB and Redis check), basic latency histogram.
- [ ] Sentry or equivalent (optional).

### Acceptance criteria

- All tests pass in CI.
- Load test produces real latency numbers for the report.
- No cross-role data leak found.

---

## Phase 10: Deployment, Demo and Documentation

### Deployment

- [ ] Production `Dockerfile` and compose file (web, postgres, redis, nginx).
- [ ] Daphne behind Nginx with WebSocket upgrade headers (`Upgrade`, `Connection`) and long read timeouts.
- [ ] Managed or containerised Postgres and Redis, with backups for Postgres.
- [ ] HTTPS (use `wss://`), static files via WhiteNoise or Nginx.
- [ ] Environment-based secrets; migration run on deploy.

### Demo preparation

- [ ] "Demo room" button that pre-creates a room with a known seed.
- [ ] A rehearsed 3-minute script: problem, live game with judges on the spectator view, a strike and a recovery, the win, then the replay.
- [ ] Fallback: a screen recording, plus a local copy of the deployment.
- [ ] Prepare answers on: race conditions, cheat prevention, determinism, scaling.

### Documentation

- [ ] Clean README: remove leftovers (for example "Show Code", "Use code with caution"), fix truncated URLs, make the room-code length consistent, make the quickstart start **both** Postgres and Redis.
- [ ] Architecture diagram that includes Redis and the channel layer.
- [ ] Protocol reference (section 5), "How to add a puzzle" guide, and the role matrix.
- [ ] Report **measured** latency and load results, not an estimated figure.
- [ ] Screenshots or a GIF, a short pitch deck, and a LICENSE.

---

## Timeline Summary

| Phase | Focus | Days (approx.) |
|---|---|---|
| 0 | Foundations | 1 |
| 1 | Models and room lifecycle | 2-3 |
| 2 | Realtime core | 4-6 |
| 3 | Puzzle engine | 7-10 |
| 4 | Role UIs (overlaps 3) | 8-13 |
| 5 | Game loop and clock | 11-12 |
| **MVP checkpoint** | **3P game fully playable** | **~Day 12-13** |
| 6 | Spectator / judge | 13-15 |
| 7 | Coordinator and 4P | 15-17 |
| 8 | Forensic replay | 17-19 |
| 9 | Hardening and testing | 19-21 |
| 10 | Deployment, demo, docs | 21-24 |

Adjust to your real deadline. If time is short, cut from the bottom: replay first, then 4P, then polish.

---

## Team Split

| Person | Owns |
|---|---|
| **A: Backend core** | Models, consumers, action pipeline, clock, deployment |
| **B: Game logic** | Generator, rules, puzzles, solver/validator, projector, unit tests |
| **C: Frontend** | `ws.js`, HUD, role UIs, polish |
| **D (or shared)** | Spectator, replay, docs, demo script, load testing |

With fewer people, merge A+D and B+C, and drop replay and 4P first.

**Working agreements**

- Freeze the protocol (section 5) and `world_state` schema by end of Phase 2.
- Small PRs, with at least one review; CI must pass before merge.
- Daily 10-minute sync; a short demo of working software at each phase end.

---

## Risk Register

| Risk | Impact | Mitigation |
|---|---|---|
| Scope too large | Unfinished demo | Strict tiers (section 2); MVP checkpoint by ~day 13 |
| Unsolvable or trivial puzzles | Bad demo | Solver and single-role validator; seed regeneration; 1,000-seed test |
| Race conditions | Corrupted state | DB row lock; concurrency tests |
| Secret leakage | Undermines the core claim | Whitelist projector; no-leak tests; DevTools check |
| Latency claim cannot be proven | Credibility loss | Measure with ping/pong and load test; report real numbers |
| WebSocket issues on venue Wi-Fi | Demo failure | Local fallback deployment, recording, hotspot backup |
| Reconnect bugs | Bad player experience | Snapshot-on-connect design; manual refresh testing |
| Spectator exposes secrets to the public | Security flaw | Judge token; read-only consumer |
| Clock task runs twice or not at all | Wrong end time | Pipeline expiry check as the source of correctness; single-runner guard |

---

## Definition of Done

- [ ] 3P game is playable start to finish by three people in separate browsers.
- [ ] Each role only ever receives its own projected data (verified by tests and DevTools).
- [ ] Timer is server-authoritative and survives refresh and reconnect.
- [ ] 1,000 seeds pass the solvability validator.
- [ ] Concurrent actions never corrupt state.
- [ ] Judge dashboard works with a token and is read-only.
- [ ] Measured latency and load numbers are documented.
- [ ] README is clean, accurate and reproducible from scratch.
- [ ] Deployed instance plus a backup demo path exist.
- [ ] (Stretch) 4P mode and forensic replay work and replay matches live state.

---

## Appendix: Reference Snippets

### A. Safe room code alphabet

```python
import secrets
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L

def new_room_code(n=6):
    return "".join(secrets.choice(ALPHABET) for _ in range(n))
```

### B. Channel layer and ASGI setup

```python
# settings/base.py
INSTALLED_APPS = ["daphne", "django.contrib.admin", ..., "channels", "apps.lobby", "apps.game", "apps.spectate"]
ASGI_APPLICATION = "config.asgi.application"
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [env("REDIS_URL", default="redis://redis:6379/0")]},
    }
}
```

```python
# config/asgi.py
import os
from django.core.asgi import get_asgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from channels.security.websocket import AllowedHostsOriginValidator
import config.routing

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AllowedHostsOriginValidator(
        AuthMiddlewareStack(URLRouter(config.routing.websocket_urlpatterns))
    ),
})
```

### C. Action pipeline skeleton

```python
from django.db import transaction

def process_action(session_id, participant, action, payload, client_seq):
    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(id=session_id)
        if session.status != "ACTIVE":
            raise ActionError("game_not_active")
        if timezone.now() >= session.expires_at:
            end_game(session, "LOST", reason="timeout")
            raise ActionError("time_expired")

        state = session.world_state
        if not rules.can_perform(participant.role, action, state):
            raise ActionError("not_allowed")

        new_state, feedback = rules.apply(action, payload, state)
        session.world_state = new_state
        session.version += 1

        seq = next_event_seq(session)
        GameEventLog.objects.create(
            session=session, seq=seq, role=participant.role,
            action_type=action, payload=payload, result=feedback,
        )

        outcome = rules.check_outcome(new_state)
        if outcome:
            session.status = outcome
            session.ended_at = timezone.now()
        session.save()

    broadcast_projected(session)      # after commit: one projected payload per role
    return feedback
```

### D. Projector skeleton (whitelist style)

```python
def project(state: dict, role: str) -> dict:
    base = {
        "version": state["version"],
        "strikes": state["strikes"],
        "max_strikes": state["max_strikes"],
        "progress": state["progress"],
    }
    return {**base, **PROJECTORS[role](state)}

def _hacker(state):
    return {"serial": state["secrets"]["serial"], "feed": state["puzzles"]["otp"]["cipher"]}

def _analyst(state):
    return {"rulebook": state["puzzles"]["wires"]["rules"], "matrix": state["puzzles"]["otp"]["matrix"]}

def _agent(state):
    return {"wires": state["puzzles"]["wires"]["visible"], "controls": state["controls"]}

PROJECTORS = {"hacker": _hacker, "analyst": _analyst, "agent": _agent, "coordinator": _coordinator}
```

### E. No-leak test idea

```python
def test_no_cross_role_leak():
    state = generate(seed=42, mode="3P")
    secrets_by_role = collect_secrets(state)          # e.g. serial, wire solution, OTP answer
    for role in ROLES:
        view = json.dumps(project(state, role))
        for other, values in secrets_by_role.items():
            if other != role:
                for v in values:
                    assert str(v) not in view
```

### F. Nginx WebSocket location

```nginx
location /ws/ {
    proxy_pass http://web:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_read_timeout 3600s;
}
```
