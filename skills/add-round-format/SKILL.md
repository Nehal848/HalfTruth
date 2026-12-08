---
name: add-round-format
description: Add a new System Rescue challenge type or puzzle format with role projections, validator rules, and content schema tests.
---

# Add Round / Challenge Format Skill

1. **Schema & Validator (L1):** Define payload/schema rules in `apps/game/rescue/schemas.py` and zero-execution validation in `apps/game/rescue/validator.py`.
2. **Projector Isolation:** Project only non-secret fields per role in `apps/game/rescue/projector.py` and update `tests/architecture/projector_whitelist.json`.
3. **Role UI:** Add interactive board controls in `templates/game/roles/agent.html` (and telemetry/rules views in `hacker.html`, `analyst.html`, `coordinator.html`) using `x-text` and compiled CSS classes.
4. **Content Validation:** Add schema-validated examples in `content/rescue/*.json` and full end-to-end solver coverage in `tests/test_system_rescue.py`.
5. **Verify:** Run `scripts/arch`, `pytest tests/test_system_rescue.py`, and `scripts/verify`.
