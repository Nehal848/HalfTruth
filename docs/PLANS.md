# Execution Plans Guide (`PLANS.md`)

## When an Exec Plan Is Required
Create a numbered plan in `docs/exec-plans/active/NNNN-<slug>.md` whenever a change:
1. Spans more than one sitting, OR
2. Modifies game rules, projections, pipeline order, or `ENGINE_VERSION`, OR
3. Touches more than 5 files.

## Plan Template
Every plan must include:
- YAML front-matter (`title`, `status`, `owner`, `created`, `last_verified`, `verified_by`, `source`)
- **Goal** (1–2 sentences) & **Non-Goals**
- **Context** links to product specs and design docs
- **Steps** as `- [ ]` checkboxes with exact verification commands
- **Decision Log** & **Progress Log** (updated at least every 14 days while active)
- **Rollback Plan** & **Done When** measurable acceptance criteria

## Active & Completed Plans
- Baseline verification record (completed): [0001-baseline.md](exec-plans/completed/0001-baseline.md)
- Harness restructure plan (completed): [0002-harness-restructure.md](exec-plans/completed/0002-harness-restructure.md)
- Completed plans archive: [completed/README.md](exec-plans/completed/README.md)

## Agent Review Loop
1. Author agent reviews its own diff locally and runs `scripts/verify`.
2. Second review pass checks: projection whitelist leaks, determinism, layer boundaries (`scripts/arch`), tests, and doc updates (`scripts/docs-check`).
3. Escalate to humans only for product trade-offs, security exceptions, or deviations recorded in `docs/design-docs/decisions.md`.
4. Once complete, add an outcome note and move the plan file to `docs/exec-plans/completed/`.
