---
name: add-page-state
description: Add a UI route, template state, or overlay with scenario reproduction, escaping checks, and browser verification.
---

# Add Page or UI State Skill

1. **Backend & Escaping:** Serve view/context via `apps/*/views.py` without passing raw `world_state`. Render dynamic data with `{{ var }}` or Alpine `x-text` (`docs/golden-principles/escaping.md`).
2. **CSP Compliance:** Attach `nonce="{{ request.csp_nonce }}"` to scripts; add CSS to `static/css/halftruth.css` or `rescue.css` without external CDNs.
3. **Reproducible Scenario:** Add or reuse a scenario in `scripts/scenario.py` (`lobby_full`, `mid_game`, `rescue_mid_game`, `4p_lockout`, `finished`).
4. **Verify:** Run `scripts/generate-docs` if URLs changed, run `pytest tests/test_security_static.py tests/architecture/`, and capture a live browser check (`docs/references/playwright-notes.txt`).
