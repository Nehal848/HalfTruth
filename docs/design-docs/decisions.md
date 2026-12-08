---
title: "Architectural Decisions Log"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: Owner directive + Phase 0/1 checks
source: Repository implementation & owner decisions
---

# Decisions Log (Append-Only)

## ADR-001: Missing Companion Documents (2026-12-08)
- **Context:** The harness restructure prompt referenced three companion documents (`HalfTruth Master Project Prompt v2`, `Codebase Audit report`, `Education Mode Redesign Plan`) not present in the workspace.
- **Decision:** Keep explicit placeholder notice in [docs/references/source-docs/README.md](../references/source-docs/README.md) and derive product specs and architecture docs strictly from the verified running codebase, [README.md](../../README.md), [HalfTruth_Implementation_Plan.md](../../HalfTruth_Implementation_Plan.md), [docs/SYSTEM_RESCUE_PLAN.md](../SYSTEM_RESCUE_PLAN.md), and [docs/EDUCATION_IMPLEMENTATION_PLAN.md](../EDUCATION_IMPLEMENTATION_PLAN.md). Reconstructed historical items are marked explicitly.

## ADR-002: Classic + Mission System Rescue as Active UI Modes (2026-12-08)
- **Context:** Prior to the harness restructure, the project owner removed Education Mode from the lobby selector UI (`templates/lobby/mission.html`, `static/js/mission.js`, `session.html`, `room.html`, `how_to_play.html`) so users play **Classic** (`classic`) and **Mission: System Rescue** (`system_rescue`) only.
- **Decision:** Document **Classic** and **Mission: System Rescue** as the active playable modes while retaining backend `quiz`/`education` modules (`apps/game/puzzles/quiz.py`, `education_bank.py`, `education_rounds.py`) marked `deprecated` so existing backend unit tests (`tests/test_education_mode.py`) remain passing without behaviour regression.

## ADR-003: Windows Host + Docker Compose + `.venv` Hybrid Runner (2026-12-08)
- **Context:** The host has Docker Desktop 29.9.3 and a local `.venv` Python 3.12 environment, while sandboxed terminals cannot access the Docker named pipe (`//./pipe/docker_engine`).
- **Decision:** Default `scripts/*` and `scripts/*.ps1` to `docker compose --profile test run` on the host per Ground Rule 2.1, and allow `HALFTRUTH_RUNNER=local` (using `.venv`) or `HALFTRUTH_IN_CONTAINER=1` when executing inside containers or sandboxed environments.

## ADR-004: Zero-Dependency AST Layer Enforcement Alongside Baseline Ratchet (2026-12-08)
- **Context:** Installing new packages like `import-linter` into `requirements-dev.txt` changes container digests; Python's standard `ast` module enforces the exact same L0–L4 import contracts without external dependencies.
- **Decision:** Implement pure-Python AST import and boundary contract checks in `tests/architecture/` and `scripts/arch` (plus `import-linter` contract docs in `docs/architecture/LAYERS.md`) backed by a shrinking `tests/architecture/baseline.json` ratchet. Pre-existing boundary exceptions (`projector.py` `timezone.now()` fallback, 3 cross-feature imports) are recorded in `baseline.json` and `tech-debt-tracker.md` rather than silently moved until Phase 2+ tests verify zero behaviour drift.

## ADR-005: Stable Module Re-Exports Instead of Breaking Existing Import Paths (2026-12-08)
- **Context:** 25+ test modules and Django wiring import from `apps.game.pipeline`, `apps.game.projector`, `apps.game.rules`, `apps.game.puzzles.*`, and `apps.game.rescue.*`.
- **Decision:** Keep stable import paths intact and introduce package boundaries + strict layer contracts enforced by `scripts/arch` and `tests/architecture/`.
