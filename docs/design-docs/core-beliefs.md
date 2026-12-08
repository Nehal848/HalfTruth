---
title: "Core Beliefs"
status: verified
owner: engineering
last_verified: 2026-12-08
verified_by: Phase 1 repo inspection
source: Harness engineering principles + codebase invariants
---

# HalfTruth Core Agent Beliefs

1. **Repository as Memory:** If an architectural rule, decision, or invariant is not checked into `docs/` or `tests/`, it does not exist to future agents.
2. **Mechanical Enforcement Over Prose:** Prefer failing tests, linters, and AST/import contracts with teaching error messages over long checklist instructions.
3. **Asymmetric Truth Is Sacred:** No player API or WebSocket frame may ever leak another role's hidden state or answer validation rules.
4. **Server Owns Reality:** Database row locks (`apps/game/pipeline.py`), `expires_at`, and server-computed `version` + hash chains resolve every dispute; clients only send intent and display projections.
5. **Determinism Makes Everything Verifiable:** Any domain bug must be reproducible with a fixed `seed` and `GameEventLog` sequence in `apps/replay/engine.py`.
6. **Keep Humans for Judgement:** Automate checks, doc extraction, formatting, and baseline ratchets; escalate only product trade-offs, security exceptions, and prompt deviations.
