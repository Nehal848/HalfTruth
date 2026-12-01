# HalfTruth (Phase 0: Foundations)

Asymmetric real-time multiplayer escape-room engine built with Django 5 (ASGI), Django Channels, Daphne, Redis, PostgreSQL, Tailwind CSS, and Alpine.js.

## Prerequisites

- Docker & Docker Compose

## Quickstart

```bash
cp .env.example .env
docker compose up --build
```

This starts PostgreSQL (`db`), Redis (`redis`), and the Daphne ASGI server (`web`), runs migrations automatically, and serves the app at:

- **Home / WebSocket Echo Tester:** `http://localhost:8000/`
- **Health Check:** `http://localhost:8000/health`
- **WebSocket Echo Endpoint:** `ws://localhost:8000/ws/echo/`

## Running Tests

### Inside Docker (recommended)

```bash
docker compose exec web pytest
```

If `pytest` is not in the runtime image, install dev dependencies or run locally against the compose `db` and `redis` services:

### Locally (with `.venv` + compose `db` & `redis`)

```bash
pip install -r requirements-dev.txt
docker compose up -d db redis
pytest
```

### Linting & Formatting

```bash
ruff check .
black --check .
python manage.py check
```

## Project Structure

```text
HalfTruth/
├── config/                  # Django settings (base/dev/prod), ASGI, routing, URLs
├── apps/
│   ├── core/                # Base views, /health endpoint, EchoConsumer
│   ├── lobby/               # Room create/join & lobby (Phase 1+)
│   ├── game/                # Puzzle engine & game loop (Phase 1+)
│   └── spectate/            # Judge spectator & replay (Phase 6+)
├── templates/               # Base layout and core templates
├── static/                  # Static JS/CSS assets
├── tests/                   # Pytest suite (health & WebSocket consumer)
├── docker-compose.yml       # PostgreSQL, Redis, and web services
├── Dockerfile               # Python 3.12 slim + Daphne image
├── requirements.txt         # Pinned runtime dependencies
├── requirements-dev.txt     # Test, lint, and format dependencies
└── pyproject.toml           # Ruff, Black, and Pytest configuration
```

## Phases

See [HalfTruth_Implementation_Plan.md](HalfTruth_Implementation_Plan.md) for the full roadmap:

- **Phase 0:** Foundations (current)
- **Phase 1:** Data Model and Room Lifecycle
- **Phase 2:** Realtime Core
- **Phase 3:** Puzzle Engine
- **Phase 4:** Role Interfaces (Frontend)
- **Phase 5:** Game Loop and Server Clock
- **Phase 6:** Spectator / Judge Mode
- **Phase 7:** Coordinator Role and 4-Player Mode
- **Phase 8:** Forensic Replay
- **Phase 9:** Hardening and Testing
- **Phase 10:** Deployment, Demo and Documentation
