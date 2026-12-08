---
title: "Design Docs Catalogue"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: Phase 1 repo inspection
source: Repository codebase and docs/
---

# Design Documents Index

## Active System-of-Record Design Docs
- [Core Beliefs](core-beliefs.md) — `verified` — Operating principles for humans and agents in HalfTruth
- [Decisions Log](decisions.md) — `verified` — Append-only ADR & prompt deviation record
- [Projection & Secrets](projection-and-secrets.md) — `verified` — Role isolation and whitelist contract (`apps/game/projector.py`)
- [Action Pipeline](action-pipeline.md) — `verified` — Single transactional mutation path (`apps/game/pipeline.py`)
- [Clock & Supervisor](clock-and-supervisor.md) — `verified` — Server `expires_at` authority and `run_supervisor` sweeps
- [Replay & Hash Chain](replay-and-hash-chain.md) — `verified` — Tamper-evident SHA-256 chain & deterministic fold
- [Mission: System Rescue Design](system-rescue-mode.md) — `verified` — 5-subject interactive Shared Challenge Engine (`apps/game/rescue/`)
- [Education Mode Design (Legacy)](education-mode.md) — `deprecated` — Backend quiz engine retained for test parity; hidden from lobby UI

## Legacy Docs Archive (Pre-Harness Reference)
These existing pre-harness docs remain preserved in `docs/` for historical detail:
- [docs/architecture.md](../architecture.md), [docs/balance.md](../balance.md), [docs/coordinator.md](../coordinator.md), [docs/data-model.md](../data-model.md)
- [docs/forensics.md](../forensics.md), [docs/frontend.md](../frontend.md), [docs/game-loop.md](../game-loop.md), [docs/loadtest.md](../loadtest.md)
- [docs/protocol.md](../protocol.md), [docs/puzzles.md](../puzzles.md), [docs/reliability.md](../reliability.md), [docs/replay.md](../replay.md)
- [docs/runbook.md](../runbook.md), [docs/security.md](../security.md), [docs/spectator.md](../spectator.md), [docs/testing.md](../testing.md)
- [docs/threat-model.md](../threat-model.md), [docs/ui-guide.md](../ui-guide.md), [docs/adding-a-puzzle.md](../adding-a-puzzle.md)
- [docs/SYSTEM_RESCUE_PLAN.md](../SYSTEM_RESCUE_PLAN.md), [docs/ADDING_EDUCATION_TOPICS.md](../ADDING_EDUCATION_TOPICS.md), [docs/EDUCATION_ARCHITECTURE.md](../EDUCATION_ARCHITECTURE.md)
- [docs/EDUCATION_GUIDE.md](../EDUCATION_GUIDE.md), [docs/EDUCATION_IMPLEMENTATION_PLAN.md](../EDUCATION_IMPLEMENTATION_PLAN.md), [docs/EDUCATION_PROGRESS.md](../EDUCATION_PROGRESS.md)
- [docs/EDUCATION_TESTING.md](../EDUCATION_TESTING.md), [docs/QUESTION_GENERATOR.md](../QUESTION_GENERATOR.md), [docs/QUESTION_SCHEMA.md](../QUESTION_SCHEMA.md)
- [docs/demo/DEMO_SCRIPT.md](../demo/DEMO_SCRIPT.md)
