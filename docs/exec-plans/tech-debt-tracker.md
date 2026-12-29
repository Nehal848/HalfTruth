# Tech Debt & Known Gaps Tracker

Every deferred problem, baseline failure, or architectural exception has an ID, priority, impact, owner, target, and status. Gardening jobs close items with verification evidence—never silently delete rows.

| ID | Priority | Summary | Evidence / Path | Owner | Target | Status |
|---|---|---|---|---|---|---|
| **ISS-01** | Resolved | Voice JS test read-only `navigator` issue reported in historical audit | `npm test` (`20/20 passed`) | frontend | 2026-12-08 | **Closed** |
| **ISS-02** | High | 4P audio degradation reads `comms_online` / client fields—verify projection alignment | `static/js/halftruth/voice.js`, `apps/game/projector.py` | frontend | 2026-12-20 | Open |
| **ISS-03** | Medium | Auto-join / share link UX edge cases (`join_error`, `Operator` fallback) | `templates/lobby/landing.html`, `apps/lobby/views.py` | frontend | 2026-12-22 | Open |
| **ISS-04** | Medium | Legacy quiz preview routes remain even though Education UI was removed | `apps/lobby/views.py#L687-L820` | backend | 2026-12-30 | Open |
| **ISS-05** | Medium | WebSocket message limit (`GAME_MAX_MESSAGE_BYTES=8192` vs `hard_cap=16384`) | `apps/core/ws.py#L90-L100` | security | 2026-12-22 | Open |
| **GAP-01** | High | CI triggers (`push`/`pull_request`/`schedule`) were commented out in `.github/workflows/*.yml` | `.github/workflows/ci.yml`, `e2e.yml`, `nightly.yml` | devops | 2026-12-08 | Addressing in Phase 3 |
| **GAP-02** | Medium | Custom-topic Education quiz generator has no live LLM provider or budget cap | `apps/game/quiz_generator.py` | backend | N/A | Deferred (Education UI deprecated) |
| **GAP-03** | High | 13 pre-existing container pytest failures (`test_echo_consumer.py` DB access on disconnect, `DisallowedHost: testserver`, `'status'` cmd) | `docs/exec-plans/completed/0001-baseline.md` | backend | 2026-12-15 | Open |
| **GAP-04** | Medium | `black --check .` fails on 21 pre-existing Python files; `unsafe-eval` CSP noted for Alpine.js | `scripts/lint.ps1` baseline; `config/settings/base.py` | platform | 2026-12-18 | Open |
| **GAP-05** | Low | Legacy templates `play_placeholder.html`, `room_blocked.html` and JSON-only `/demo/` | `templates/game/play_placeholder.html`, `templates/lobby/room_blocked.html`, `apps/demo/` | frontend | 2026-12-30 | Open |
| **ARCH-01** | Medium | `apps/game/projector.py#L184` calls `timezone.now()` directly when `now=None` | `tests/architecture/baseline.json` | backend | 2026-12-22 | Tracked in ratchet |
| **ARCH-02** | Medium | 3 cross-feature imports (`spectate -> lobby`, `replay -> spectate`, `demo -> lobby`) & `core.ws -> game.presence` | `tests/architecture/baseline.json` | backend | 2026-12-22 | Tracked in ratchet |
