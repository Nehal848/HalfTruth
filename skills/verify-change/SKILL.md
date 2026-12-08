---
name: verify-change
description: Run HalfTruth verification gates, diagnose failures, fix issues cleanly, and repeat until green.
---

# Verify Change Skill

1. Run fast verification first:
   - Docker: `scripts/verify --fast` (or `scripts/verify.ps1 -Fast`)
   - Host `.venv`: `$env:HALFTRUTH_RUNNER="local"; powershell -File scripts/verify.ps1 -Fast`
2. If you touched `config/urls.py`, `apps/*/consumers.py`, `apps/game/rules.py`, `config/settings/base.py`, or models, run `scripts/generate-docs` before re-running `docs-check`.
3. Before opening a PR or finalizing:
   - Run full `scripts/verify`.
   - Confirm `tests/golden/` and `tests/architecture/` pass with zero skipped assertions.
   - Paste the `SUMMARY:` line into the PR template.
