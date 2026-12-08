---
name: doc-gardening
description: Detect and fix stale documentation, broken links, out-of-date generated docs, and tech-debt drift.
---

# Doc Gardening Skill

1. Run `scripts/generate-docs` and `scripts/docs-check` (`scripts/docs-check.ps1`).
2. Run `scripts/gc/weekly_gc.py` to scan for:
   - Docs older than 60/90 days (`last_verified`)
   - Unlinked docs or dead code references
   - Unused templates/static assets and TODOs without tracker IDs
   - Shrinkable entries in `tests/architecture/baseline.json`
3. Update `docs/QUALITY_SCORE.md` via `scripts/gc/update_quality_score.py` and close resolved items in `docs/exec-plans/tech-debt-tracker.md` without silently dropping rows.
