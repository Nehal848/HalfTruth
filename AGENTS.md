# AGENTS.md

HalfTruth: a real-time co-op escape-room & educational mission game (Django 5, Channels, Redis, PostgreSQL).
Each player sees only their own half of the information. Server is the source of truth.

## Start here
1. Read [ARCHITECTURE.md](ARCHITECTURE.md) (10 minutes).
2. Read [docs/design-docs/core-beliefs.md](docs/design-docs/core-beliefs.md) and [docs/golden-principles/index.md](docs/golden-principles/index.md).
3. If your task spans more than one sitting or >5 files, write an exec plan: [docs/PLANS.md](docs/PLANS.md).

## Map
- Product specs: [docs/product-specs/index.md](docs/product-specs/index.md) (Classic, System Rescue, Lobby, Judge/Replay)
- Design docs: [docs/design-docs/index.md](docs/design-docs/index.md) (pipeline, projection, clock, replay, decisions)
- Architecture layers: [docs/architecture/LAYERS.md](docs/architecture/LAYERS.md) (L0–L4 import contracts)
- Security & Reliability: [docs/security.md](docs/security.md), [docs/reliability.md](docs/reliability.md)
- Frontend & Design: [docs/frontend.md](docs/frontend.md), [docs/DESIGN.md](docs/DESIGN.md), [docs/PRODUCT_SENSE.md](docs/PRODUCT_SENSE.md)
- Quality & Debt: [docs/QUALITY_SCORE.md](docs/QUALITY_SCORE.md), [docs/exec-plans/tech-debt-tracker.md](docs/exec-plans/tech-debt-tracker.md)
- Generated reference: [docs/generated/index.md](docs/generated/index.md) (routes, WS protocol, settings, errors, limits, schema)
- Runbooks & References: [docs/runbooks/index.md](docs/runbooks/index.md), [docs/references/source-docs/README.md](docs/references/source-docs/README.md)
- Skills: [skills/index.md](skills/index.md)

## Commands (run via Docker Compose by default; `HALFTRUTH_RUNNER=local` for `.venv`)
- `scripts/up` (`scripts/up.ps1`) — start the Compose stack (`db`, `redis`, `web`, `supervisor`)
- `scripts/test` (`scripts/test.ps1`) — unit & integration tests (`pytest` + `npm test`)
- `scripts/lint` (`scripts/lint.ps1`) — `ruff`, `black --check`, `mypy`, `bandit`, `pip-audit`
- `scripts/arch` (`scripts/arch.ps1`) — layer boundary & structural architecture tests
- `scripts/docs-check` (`scripts/docs-check.ps1`) — knowledge-base & generated-doc freshness checks
- `scripts/e2e` (`scripts/e2e.ps1`) — Playwright browser suite
- `scripts/verify` (`scripts/verify.ps1`) — full verification pipeline + golden tests + `verify_replay --all`
- `scripts/generate-docs` — regenerate `docs/generated/*` from source code
- `scripts/worktree-up <name>` / `scripts/worktree-down <name>` — isolated per-task Compose stack
- `scripts/scenario <name>` — seed reproducible game states

## Rules that matter most
1. Never send raw `world_state` to a client. Everything goes through `apps/game/projector.py`.
2. Every player action goes through the single locked pipeline in `apps/game/pipeline.py`.
3. Game domain logic (`L1`) is pure and deterministic (same seed + event log = same state).
4. Time is owned by the server (`expires_at`). Clients only display countdowns.
5. Escape all user text (`x-text`, autoescape). Never render user text with `|safe` or `x-html`.
6. Changing rules or projections? Bump `ENGINE_VERSION` (`apps/game/models.py`) and preserve replay compatibility.
7. Every behaviour change ships with tests in the same change.
8. Never hand-edit `docs/generated/`. Fix the generator and run `scripts/generate-docs`.

## Where to write things down
- Architectural decisions & deviations: [docs/design-docs/decisions.md](docs/design-docs/decisions.md)
- Execution plans (active & completed): [docs/PLANS.md](docs/PLANS.md), [completed](docs/exec-plans/completed/README.md)
- Deferred bugs & debt: [docs/exec-plans/tech-debt-tracker.md](docs/exec-plans/tech-debt-tracker.md)

## Before opening a PR
Run `scripts/verify` (or `scripts/verify.ps1`), paste the summary line into the PR template, and update touched docs.
