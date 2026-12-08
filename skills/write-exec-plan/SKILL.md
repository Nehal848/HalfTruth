---
name: write-exec-plan
description: Create, update, and close execution plans under docs/exec-plans/ per docs/PLANS.md.
---

# Write Execution Plan Skill

1. Check triggers in `docs/PLANS.md`: create a plan in `docs/exec-plans/active/NNNN-<slug>.md` whenever work spans >1 sitting, >5 files, or touches rules/projections/pipeline.
2. Include YAML front matter (`title`, `status`, `owner`, `created`, `last_verified`, `verified_by`, `source`), Goal, Non-Goals, Steps (`- [ ]`), Decision Log, Progress Log, Rollback Plan, and Done When.
3. Update Progress Log dates whenever resuming work (`scripts/docs-check` enforces <=14-day freshness on active plans).
4. On completion, record outcome summary and move to `docs/exec-plans/completed/`.
