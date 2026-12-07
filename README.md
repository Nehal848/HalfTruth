# HalfTruth

Asymmetric real-time multiplayer escape-room & learning engine built with Django 5 (ASGI), Django Channels, Daphne, Redis, PostgreSQL, Tailwind CSS, Alpine.js, and Three.js.

Every player sees only their own half of the information, and no one can win alone. Teams talk out loud to combine clues and solve modules before the server's countdown expires or strikes reach the difficulty limit (4 on Easy, 3 on Normal, 2 on Hard).

## Game Modes

- **Classic Mission:** Teams disarm two simultaneous modules (**Wires** + **Cipher/OTP**) under strike and time limits in **3P** or **4P** mode.
- **Education Mission:** Topic-driven learning mode with curated question banks (`Networking`, `Cybersecurity`, `Python`, `Biology`, `History`) or optional custom topics (`QUESTION_GENERATOR_BACKEND`), **3 / 5 / 7 quiz rounds**, Hacker `hint` clues, 4P Coordinator `review_token` eliminations, pass marks, and post-round explanations.

## Roles & Modes

| Role | Sees | Controls |
|---|---|---|
| **Hacker** | Hardware serial (`diag`), encrypted feed/header (`scan`), and quiz clues (`hint` in Education) | CLI terminal (`help`, `diag`, `scan`, `hint`, local `clear`) |
| **Analyst** | Ordered wire rulebook (live filter & strikethrough), OTP decode tables, topic glossary, quiz stems, local notes, and 4P Ops Manual | Advisory only (no game controls) |
| **Field Agent** | 4–6 coloured/patterned wires, status LED, keypad, and quiz answer options (A–D) | Cut wires (with confirm step), 4P 3-digit Auth code, OTP submission, quiz answers |
| **Coordinator** *(4P only)* | Comms/Vault power split, reactor heat gauge, 3 cooling vents, 3-digit Auth code (when Vault is boosted high) | Power split slider, vents (max 2 open, cooldowns), one-time 2s hold Dead-Man Override, Review tokens (Education) |

## Architecture

```mermaid
flowchart LR
    B["Browsers (Player / Judge / Replay)"] -->|HTTP + WebSocket| D["Daphne ASGI"]
    D --> DJ["Django 5 + Channels"]
    DJ -->|Transactional Pipeline & Event Log| PG[("PostgreSQL")]
    DJ -->|Channel Layer / Presence / Rate Limits / Metrics| R[("Redis")]
    S["run_supervisor"] -->|Expiry / 4P Heat & Vents / Abandonment| PG
    S -->|Broadcast Updates| R
```

## Tech Stack

- **Backend & Realtime:** Python 3.12, Django 5.2, Daphne 4.2, Django Channels 4.3, `channels-redis`
- **Data & Caching:** PostgreSQL (`psycopg`), Redis, WhiteNoise, `django-environ`
- **Frontend (Zero Runtime CDNs):** Django Templates, compiled Tailwind CSS (`v3.4.17`), vendored Alpine.js, vendored Three.js (3D landing scene)
- **Observability & Quality:** `prometheus-client` (`/metrics`), `sentry-sdk`, `pytest`, Node.js test runner, `ruff`, `black`, `mypy`, `bandit`

## Project Structure

```text
HalfTruth/
├── config/          # Settings (base/dev/prod), ASGI, WSGI, URLs, WebSocket routing
├── apps/
│   ├── core/        # Health, readiness, version, metrics, CSP & rate limiting
│   ├── lobby/       # Landing, mission select, room create/join, role claims, lobby WS
│   ├── game/        # Models, generator, puzzle plugins, rules, projector, pipeline, 4P env, supervisor
│   ├── spectate/    # Judge hub & live 2x2 spectator dashboard
│   ├── replay/      # Deterministic replay engine, hash-chain verification, JSON export
│   └── demo/        # DEMO_MODE-gated demo room & bot helpers
├── content/banks/   # Curated Education question banks (JSON)
├── templates/       # Django templates & role UIs
├── static/          # Compiled CSS, JS modules, vendored Alpine.js & Three.js
├── docs/            # Architecture, protocol, puzzles, security, replay & runbook docs
├── loadtest/        # Async HTTP + WebSocket load harness & baseline config
├── scripts/         # Local verification & Render startup scripts
└── tests/           # Python & JS test suites
```

## Key Features

- **Landing & Lobby:** 3D Three.js interactive landing (`/`), mission type selector (`/mission/`), create/join session (`/session/`), `?code=` direct share-link auto-join, exclusive role claiming, ready checks, host kick & 3P/4P mode switching, and `/how-to-play/` briefing.
- **Education Mode:** Topic-based asymmetric quiz rounds (`Networking`, `Cybersecurity`, `Python`, `Biology`, `History`, plus `QuestionGenerator` interface via `QUESTION_GENERATOR_BACKEND`), Hacker `hint` command, Coordinator `Review token`, and per-round explanations.
- **Tactical Voice Comms (WebRTC):** Built-in peer-to-peer voice over Django Channels signaling, Lobby Mic Pre-Check, HUD **Join Voice / Mute / Push-to-Talk (`Space` or `V`)**, per-role volume sliders, speaking indicators, and 4P `comms_power` radio degradation.
- **Authoritative Server Loop:** Single transactional action pipeline (`apps/game/pipeline.py`), strict per-role whitelist projection (`apps/game/projector.py`), server-owned countdown with reconnect/refresh recovery, and a background supervisor (`run_supervisor`) for expiry, 4P thermal/vent settlement, and abandonment detection.
- **Judge Dashboard (`/spectate/<code>/?token=...` & `/judge/`):** Token-gated, read-only 2×2 role panes, raw God View, live event feed, and latency/health metrics.
- **Forensic Replay (`/replay/<code>/`):** Server-computed move-by-move timeline with hash-chained event log verification (`verify_replay`, `export_replay`).
- **Demo Mode (`DEMO_MODE=True`):** Optional `/demo/` scenario hub (`3p_clean`, `3p_strike`, `4p_overheat`, `education`) with `BOT` players (returns `404` when disabled; see [Demo Script](docs/demo/DEMO_SCRIPT.md)).
- **Hardening & Observability:** Nonce-based CSP, zero external CDNs (vendored Alpine.js, Three.js & Tailwind CSS `v3.4.17`), WebSocket origin validation, Redis rate limiting, `/health`, `/ready`, `/version`, and `/metrics`.

## Prerequisites

- Docker Desktop (Windows, macOS, or Linux) with Docker Compose v2
- *(Optional, for local host testing)* Python 3.12+, Node.js 22+, and Playwright + Chromium

## Quickstart (One-Command Docker Startup)

No manual dependency installation, database setup, or `.env` creation is required to get started:

```bash
docker compose up --build -d
```

This builds the multi-stage image (compiling Tailwind CSS and collecting static assets), starts PostgreSQL (`db`), Redis (`redis`), the Daphne ASGI server (`web`), and the background clock/presence supervisor (`supervisor`), runs database migrations automatically, and waits for service health checks.

### Key URLs

- **Home (3D Landing):** `http://localhost:8000/`
- **Mission Type / Create or Join:** `http://localhost:8000/mission/` & `http://localhost:8000/session/`
- **How to Play:** `http://localhost:8000/how-to-play/`
- **Judge Hub (staff):** `http://localhost:8000/judge/`
- **Demo Hub (`DEMO_MODE=True`):** `http://localhost:8000/demo/`
- **Readiness / Health / Version:** `http://localhost:8000/ready`, `/health`, `/version`
- **Prometheus Metrics:** `http://localhost:8000/metrics`

### Environment Configuration (Optional)

Docker Compose runs out of the box with safe local defaults. To customize ports, secrets, or game/supervisor settings, copy `.env.example` to `.env` and edit it before starting:

```bash
cp .env.example .env
```

> **Note:** Inside Docker Compose, `DATABASE_URL` and `REDIS_URL` are automatically routed to the internal `db` and `redis` service hostnames.

### Common Docker Commands

```bash
# View live logs (all services or a specific service)
docker compose logs -f
docker compose logs -f web supervisor

# Check container & health status
docker compose ps

# Restart services
docker compose restart

# Rebuild and restart after code/config changes
docker compose up --build -d

# Stop services (preserves PostgreSQL and Redis volumes)
docker compose down

# Stop services and remove persistent volumes (clean reset)
docker compose down -v

# Optional: include self-hosted Coturn TURN server for strict NAT/firewalls
docker compose --profile turn up --build -d
```

### Running Without Docker

With Python 3.12+, PostgreSQL, and Redis running locally:

```bash
pip install -r requirements.txt
python manage.py migrate
# Terminal 1:
daphne -b 0.0.0.0 -p 8000 config.asgi:application
# Terminal 2:
python manage.py run_supervisor
```

### Production Deployment

For production behind a TLS-terminating reverse proxy (Nginx, Caddy, or ALB), use the production Compose override, which enforces `config.settings.prod`, `DEBUG=False`, and requires `SECRET_KEY`, `POSTGRES_PASSWORD`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` to be set in `.env`:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d
```

## Running the Supervisor Without Docker

```bash
python manage.py run_supervisor
python manage.py run_supervisor --once          # single sweep pass (cron / restart recovery)
```

Settings defaults (configurable via `.env`):
- `SUPERVISOR_MAX_SLEEP_SECONDS=1.0`
- `PRESENCE_STALE_SECONDS=25`
- `GAME_ABANDON_SECONDS=120`
- `GAME_MAX_TOTAL_EXTENSION_SECONDS=120`
- `STRIKE_TIME_PENALTY_SECONDS=0`

## Running a 4-Player Game Locally (Five Browser Windows)

1. Start the stack (`docker compose up --build -d`) and open `http://localhost:8000/`.
2. Create a room with Mode `4P` and claim `Hacker`.
3. Open three incognito/separate-browser sessions (or different browsers/profiles so Django session cookies differ) and join the room code as `Analyst`, `Field Agent`, and `Coordinator`.
4. Mark all four ready, copy the **Judge Link** in the host lobby, and open it in a 5th window to watch the live 2×2 Judge Dashboard (`God View`, answer key, live Coordinator telemetry).
5. **Play flow:** Coordinator opens cooling vents and boosts Vault (`>= auth_reveal_vault` per Analyst's Ops Manual) to read the 3-digit Auth Code, restores Comms (`>= hacker_terminal_comms`) while keeping Vault `>= otp_vault`, Hacker runs `diag`/`scan`, Agent disarms Wires, enters Auth Code, and submits OTP.

### Offline 4P Simulation & Balance Commands

```bash
python manage.py simulate_game --mode 4P --show-solution
python manage.py simulate_game --mode 4P --idle-coordinator
python manage.py balance_report --seeds 300
```

### Forensic Replay, Integrity Audit & Retention Commands

Once a match ends (`WON` or `LOST`), players see **View replay**, judges see **Open replay**, and staff judges see finished rooms at `/judge/`:

```bash
python manage.py verify_replay ABC123
python manage.py verify_replay --all --json
python manage.py export_replay ABC123 --out replay-ABC123.json
python manage.py cleanup_rooms --dry-run
```

Replay & retention environment settings (`config/settings/base.py`):
- `ENGINE_VERSION="1"`
- `REPLAY_IDLE_GAP_SECONDS=15`
- `REPLAY_NEAR_MISS_HEAT=90`
- `REPLAY_CACHE_TTL=3600`
- `REPLAY_MAX_FRAMES=2000`
- `REPLAY_RATE_LIMIT_PER_MIN=60`
- `FINISHED_SESSION_RETENTION_DAYS=30`

## Judge Hub & Spectator Access

Create a staff judge account to access `GET /judge/` (live room directory):

```bash
python manage.py create_judge_user --username judge --password "change-me"
```

Spectator settings defaults (configurable via environment variables):
- `JUDGE_MAX_SPECTATORS=20`
- `JUDGE_MSG_RATE_PER_SEC=5`
- `JUDGE_EVENT_BACKLOG=200`
- `JUDGE_METRICS_INTERVAL_SECONDS=2.0`
- `JUDGE_FAILED_ATTEMPTS_LIMIT=10`
- `JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS=300`
- `METRICS_WINDOW_SIZE=200`

## Running Tests & Linting

### Python Unit & Integration Tests (against Compose `db` and `redis`)

```bash
docker compose up -d db redis
pytest -m "not slow"
pytest -m slow          # 1,000-seed validator stress test + 20-spectator load benchmark
```

### Frontend JS Logic Tests (Node 22 built-in runner)

```bash
npm test
```

### Playwright E2E Tests (includes timeout supervisor & tab-disconnect scenarios)

```bash
pip install -r requirements-e2e.txt
playwright install chromium
docker compose up -d db redis
pytest -m e2e
```

### Lint, Format & Checks

```bash
ruff check .
black --check .
python manage.py check
python manage.py makemigrations --check --dry-run
```

## Documentation

- [Implementation Plan](HalfTruth_Implementation_Plan.md)
- [Frontend Guide](HalfTruth_Frontend_Guide.md)
- [Data Model (Phase 1)](docs/data-model.md)
- [WebSocket Protocol](docs/protocol.md)
- [Puzzle Engine Reference (Phases 3 & 7)](docs/puzzles.md)
- [Coordinator & 4P Mechanics (Phase 7)](docs/coordinator.md)
- [4P Environment Balance Report (Phase 7)](docs/balance.md)
- [Forensic Replay Contract & Schema (Phase 8)](docs/replay.md)
- [Judge Forensics & Audit Guide (Phase 8)](docs/forensics.md)
- [Adding a New Puzzle](docs/adding-a-puzzle.md)
- [Frontend Architecture (Phase 4)](docs/frontend.md)
- [UI Guide & Layouts (Phases 4, 7 & 8)](docs/ui-guide.md)
- [Game Loop, Supervisor & Replay Contract (Phases 5, 7 & 8)](docs/game-loop.md)
- [Spectator / Judge Guide (Phases 6–8)](docs/spectator.md)
- [Architecture & Isolation (Phase 6)](docs/architecture.md)
- [Threat Model (Phase 9)](docs/threat-model.md)
- [Security Architecture & Controls (Phase 9)](docs/security.md)
- [Reliability & Failure Recovery (Phase 9)](docs/reliability.md)
- [Load Testing & SLOs (Phase 9)](docs/loadtest.md)
- [Testing & Quality Gates (Phase 9)](docs/testing.md)
- [Operations Runbook (Phase 9)](docs/runbook.md)
- [Demo Script & Judge Q&A](docs/demo/DEMO_SCRIPT.md)

## Phases

See [HalfTruth_Implementation_Plan.md](HalfTruth_Implementation_Plan.md) for the full roadmap:

- **Phase 0:** Foundations (complete)
- **Phase 1:** Data Model and Room Lifecycle (complete)
- **Phase 2:** Realtime Core (`pipeline.py`, `rules.py`, `projector.py`, `GameConsumer`) (complete)
- **Phase 3:** Puzzle Engine (Wires, OTP, Generator, Validator, Bot) (complete)
- **Phase 4:** Role Interfaces / Frontend (complete)
- **Phase 5:** Game Loop and Server Clock (complete)
- **Phase 6:** Spectator / Judge Mode (complete)
- **Phase 7:** Coordinator Role and 4-Player Mode (complete)
- **Phase 8:** Forensic Replay (complete)
- **Phase 9:** Hardening, Reliability, Observability & Testing (complete)
- **Phase 10:** Education Mode, 3D Landing Polish & Docs (complete)

## Deploying to Render (Single-Service Free Tier)

1. Create a **PostgreSQL** instance and a **Key Value (Redis)** instance on Render and copy their internal URLs.
2. Create a **Docker Web Service** pointing to this repository, set **Health Check Path** to `/health`, and set **Docker Command** to:
   ```sh
   sh scripts/start_render.sh
   ```
3. Configure **Environment Variables**:
   - `DJANGO_SETTINGS_MODULE=config.settings.prod`
   - `DEBUG=False`
   - `SECRET_KEY=<generated-random-secret>`
   - `DATABASE_URL=<internal-postgres-url>`
   - `REDIS_URL=<internal-redis-url>`
   - `ALLOWED_HOSTS=<your-service>.onrender.com`
   - `CSRF_TRUSTED_ORIGINS=https://<your-service>.onrender.com`
   - `TRUSTED_PROXY_COUNT=1`
