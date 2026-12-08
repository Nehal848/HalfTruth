---
name: change-rules
description: Safely modify game rules, timers, or initial-state generation while preserving replay compatibility.
---

# Change Rules Safely Skill

1. **Create Exec Plan:** Rules/projection changes require a plan in `docs/exec-plans/active/` (`docs/PLANS.md`).
2. **Bump `ENGINE_VERSION`:** Update `ENGINE_VERSION` in `apps/game/models.py` whenever initial state generation or `rules.apply` semantics change.
3. **Update Golden Snapshots Intentionally:** Run `tests/golden/`, review every hash diff carefully, and regenerate `tests/golden/snapshots/*.json` only when intentional rule changes are verified.
4. **Verify Replay:** Run `python manage.py verify_replay --all --json` and `pytest tests/test_replay_unit.py tests/golden/`.
5. **Document Decision:** Append rationale to `docs/design-docs/decisions.md`.
