---
title: "0001: Harness Baseline Verification Record"
status: verified
owner: engineering
created: 2026-12-08
last_verified: 2026-12-08
verified_by: scripts/test.ps1, scripts/lint.ps1, pytest tests/golden/
source: Harness Restructure Phase 0
---

# 0001: Baseline & Safety Net

## Goal
Establish container-backed test/lint tooling (`Dockerfile` `dev` stage, `docker-compose.yml` `test` and `e2e` profiles, `scripts/test`, `scripts/lint`, `scripts/e2e`), create deterministic golden snapshots under `tests/golden/`, and record baseline gate measurements before any repository restructuring.

## Non-Goals
- Do not fix pre-existing test/formatting failures during Phase 0.
- Do not change runtime game behaviour, projections, or replay formats.

## Measured Baseline Gates

| Gate | Command | Passed | Failed / Deselected | Duration | Notes |
|---|---|---|---|---|---|
| **Ruff lint** | `scripts/lint.ps1` (`ruff check .`) | 100% | 0 | incl. in 76.9s lint run | Clean across repo. |
| **Black check** | `scripts/lint.ps1` (`black --check .`) | 129 files | 21 files would reformat | incl. in 76.9s lint run | Baseline formatting drift across 21 files (incl. `apps/game/rescue/*`, `tests/golden/snapshot_helpers.py`). |
| **Mypy type check** | `scripts/lint.ps1` (`mypy apps config`) | 99 files | 0 errors | incl. in 76.9s lint run | Strict mode on core modules passes. |
| **Bandit SAST** | `scripts/lint.ps1` (`bandit -r apps config -c .bandit -q`) | 100% | 0 | incl. in 76.9s lint run | Clean. |
| **Pip-Audit** | `scripts/lint.ps1` (`pip_audit -r requirements.lock`) | 100% | 0 vulnerabilities | incl. in 76.9s lint run | Clean against locked production deps. |
| **Docker Pytest Suite** | `scripts/test.ps1` (`docker compose --profile test run --rm test sh scripts/test`) | 157 | 13 failed, 17 deselected | 105.46s | Pre-existing container baseline failures in `test_echo_consumer.py` (4), `test_security_ws.py` (2), `test_spectator.py` (3), `test_phase5_loop_and_supervisor.py` (1), `test_pipeline_and_consumer.py` (1), `test_reliability.py` (1), `test_replay_db_and_views.py` (1); see tech-debt tracker. |
| **JS Unit Tests (Node)** | `scripts/test.ps1` (`npm test`) | 20 | 0 | 0.81s (container) | All 20 subtests pass cleanly (incl. voice glare-free & step_nav). |
| **Golden Snapshot Suite** | `pytest tests/golden/ -v` | 4 | 0 | 1.74s | Initial-state hashes, 3P/4P scripted frame/final hashes, `verify_replay --all`, and interface snapshots match. |

## Seeded-Failure Proof (Phase 0 Acceptance)
- Deliberate 1-line edit to `apps/game/puzzles/wires.py` (`WIRE_PATTERNS = ("dotted", "striped", "solid")`):
  - `pytest tests/golden/test_golden_baselines.py::test_golden_initial_state_hashes_match tests/golden/test_golden_baselines.py::test_golden_scripted_playthrough_projection_and_final_hashes -q` -> **2 failed** (`AssertionError` hash mismatch in 1.24s).
- Reverted `apps/game/puzzles/wires.py`:
  - `pytest tests/golden/ -v` -> **4 passed** in 1.74s.

## Deviations Recorded
- Host machine has `.venv` Python 3.12 installed alongside Docker Desktop 29.9.3; `scripts/test.ps1` and `scripts/lint.ps1` run via Docker Compose by default and support `HALFTRUTH_RUNNER=local` when executing in sandboxed host environments.
- Historical note: the prompt referenced a voice navigator failure (`ISS-01`), which is already resolved in current `npm test` (`20/20` pass).

## Outcome
Phase 0 baseline record verified on 2026-12-08 and archived to `docs/exec-plans/completed/` on 2026-12-28. Open pre-existing baseline failures remain tracked as `GAP-03` in [tech-debt-tracker.md](../tech-debt-tracker.md).
