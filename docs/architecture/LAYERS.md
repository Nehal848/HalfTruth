# Architecture Layers & Import Contracts

HalfTruth follows a strict 5-layer dependency hierarchy (**L0 -> L1 -> L2 -> L3 -> L4**). A module may import only from its own layer or lower layers.

## Layer Definitions

| Layer | Label | Contents | May Depend On | Forbidden Imports / Calls |
|---|---|---|---|---|
| **L0** | Foundation | `config/settings/*`, `apps/core/{logging,ratelimit,ws,middleware,prom_metrics,sentry,context_processors}.py` | Stdlib, Django settings | Any `apps.lobby`, `apps.game`, `apps.spectate`, `apps.replay`, `apps.demo` (`apps/core/ws.py` -> `apps.game.presence` is recorded in baseline) |
| **L1** | Domain (Pure) | `apps/game/puzzles/*`, `apps/game/rescue/*`, `apps/game/{rules,validator,environment,sequence,canonical,projector}.py`, `apps/replay/{engine,classify}.py` | L0 | `django.db`, `channels`, `redis`, `django.http`, `apps.lobby`, `apps.spectate`, `time.time`, `datetime.now`, `timezone.now`, `uuid.uuid4` |
| **L2** | Services | `apps/game/{pipeline,broadcast,generator,services,models,bot,events,metrics,presence}.py`, `apps/game/management/commands/run_supervisor.py` | L0, L1 | Views, consumers, templates |
| **L3** | Features | `apps/lobby/services.py`, `apps/spectate/security.py`, `apps/replay/services.py`, `apps/demo/*` | L0, L1, L2 | Cross-feature internal imports (must use public `services.py` only) |
| **L4** | Delivery | `*/views.py`, `*/consumers.py`, `*/urls.py`, `templates/`, `static/js/` | L0–L3 | Direct unprojected `world_state` leaks to players |

## Enforcement & Ratchet
- Run `scripts/arch` (or `scripts/arch.ps1` / `pytest tests/architecture/ -v`) to execute all boundary, projector whitelist, action registry, template escaping, and settings doc checks.
- Pre-existing legacy violations are tracked in `tests/architecture/baseline.json`. The ratchet fails if **any new violation is introduced** or if a **tracked violation is fixed without shrinking `baseline.json`** (preventing silent regressions and keeping debt monotonically decreasing).
- Every failure message identifies the exact file, rule violated, architectural rationale, remediation steps, and a link back to this document.
