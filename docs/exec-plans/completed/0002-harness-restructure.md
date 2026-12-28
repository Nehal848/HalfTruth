---
title: "0002: Harness-Style Repository Restructure"
status: completed
owner: engineering
created: 2026-12-08
last_verified: 2026-12-08
verified_by: Phases 0–5 complete; archived 2026-12-28
source: Harness Restructure Prompt
---

# 0002: Harness-Style Repository Restructure

## Goal
Transform HalfTruth into an agent-first engineering repository across Phases 0–5 without changing observable runtime behaviour. Non-goals: adding new game modes, rewriting existing puzzle rules, or altering replay formats.

## Context
- Map: [AGENTS.md](../../../AGENTS.md) and [ARCHITECTURE.md](../../../ARCHITECTURE.md)
- Decisions: [docs/design-docs/decisions.md](../../design-docs/decisions.md)

## Steps
- [x] Phase 0: `Dockerfile` `dev` stage, `docker-compose.yml` `test`/`e2e` profiles, `scripts/{test,lint,e2e}`, `tests/golden/`, `0001-baseline.md`, seeded-failure proof
- [x] Phase 1: `AGENTS.md`, `ARCHITECTURE.md`, `docs/` system of record, golden principles, product specs, runbooks, tech-debt tracker
- [x] Phase 2: `tests/architecture/` + `scripts/arch` + shrinking `baseline.json` ratchet + seeded illegal-import proof
- [x] Phase 3: `scripts/generate-docs`, `docs/generated/*`, `scripts/docs-check`, `scripts/verify`, `.github/workflows/`, PR template
- [x] Phase 4: `scripts/worktree-up` / `worktree-down`, `observability` Compose profile, `scripts/scenario`, `skills/*/SKILL.md`
- [x] Phase 5: `scripts/gc/*`, `.github/workflows/gc-weekly.yml`, generated `docs/QUALITY_SCORE.md`, at least one real cleanup fix

## Decision Log
- 2026-12-08: Documented missing companion owner docs (ADR-001), Classic + System Rescue UI state (ADR-002), and AST layer enforcement + `.venv` hybrid fallback (ADR-003, ADR-004).

## Progress Log
- 2026-12-08: Completed Phase 0 (golden tests 4/4, seeded generator break proven, container baseline recorded), Phase 1 (`AGENTS.md`, `ARCHITECTURE.md`, structured `docs/`), Phase 2 (9/9 layer tests + shrinking `baseline.json` + seeded illegal-import proof), Phase 3 (7 generated docs, `docs-check` + seeded broken-link/stale-doc proofs, `scripts/verify`, CI workflows), Phase 4 (isolated worktree stacks, Prometheus observability profile, `scripts/scenario`, 7 repo skills), and Phase 5 (`weekly_gc.py`, generated `QUALITY_SCORE.md`, removed dead `static/css/landing.css`).
- 2026-12-28: Archived to `docs/exec-plans/completed/` after all 6 phases were checked off.

## Rollback Plan
All Phase 0–5 additions are additive docs, scripts, tests, and workflows; behaviour-preserving invariants are continuously guarded by `tests/golden/`.

## Done When
`scripts/verify` passes on a clean tree, seeded failures prove every phase gate, two isolated worktree stacks run side by side, and `QUALITY_SCORE.md` is generated from real repository metrics.
