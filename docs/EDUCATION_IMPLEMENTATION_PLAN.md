# Education Mode Implementation Plan

## 1. Existing Components Reused
- **Session & Participation (`apps/game/models.py`, `apps/lobby/services.py`)**: Uses `GameSession` (`mode`, `difficulty`, `mission_type`, `world_state`, `initial_state`, `end_reason`, hash-chained events) and `PlayerParticipant` (`role`, `nickname`, `ready`, `session_key`) without duplicating models.
- **Transaction-Safe Pipeline & Clock (`apps/game/pipeline.py`, `apps/game/rules.py`, `apps/game/environment.py`)**: Processes `terminal_cmd`, `quiz_submit`, `review_token`, and environmental heat/clock ticks atomically under row locks (`SELECT ... FOR UPDATE`).
- **WebSocket Consumers (`apps/game/consumers.py`, `apps/lobby/consumers.py`)**: Broadcasts role-projected states, lobby snapshots, and presence updates over Channels without adding parallel socket consumers.
- **Forensic Replay & Judge (`apps/replay/engine.py`, `apps/replay/services.py`, `apps/spectate/views.py`)**: Replays deterministic `initial_state.quiz` snapshots without external calls during replay and projects read-only Education metrics to the Judge dashboard.

## 2. Extended & Education-Specific Modules
- **Mission Configuration (`templates/lobby/mission.html`, `static/js/mission.js`, `apps/lobby/views.py`)**: Supports `Education` vs `Classic`, 5 presets (`Networking`, `Cybersecurity`, `Python`, `Biology`, `History`), `Custom` topic entry, `3` / `5` / `7` gates, and `Relaxed Classroom Mode`.
- **Sequential Gate Engine (`apps/game/sequence.py`, `apps/game/education_rounds.py`)**: Drives `quiz:0 .. quiz:(R-1)` sequential knowledge gates across 6 asymmetric puzzle formats (`split_question`, `half_truth`, `decode_term`, `odd_one_out`, `match_pairs`, `order_chain`).
- **Question Banks & Generator (`content/banks/*.json`, `apps/game/education_bank.py`, `apps/game/quiz_generator.py`)**: Stores >=30 validated questions per preset topic, deterministic seeded tier selection, safety filters, `QUESTION_GENERATOR_BACKEND=none` default guard, and host preview/regenerate/remove endpoints (`/room/<code>/quiz-preview/`, `/room/<code>/quiz/regenerate/`, `/room/<code>/quiz/remove/<id>/`).
- **Topic Skins (`apps/game/skins/*.json`, `apps/game/skins_loader.py`)**: Presentation-only JSON skins for all 5 preset topics and Classic fallback for custom topics, preserving Classic Wires & OTP solvability.
- **Role UI & Report (`templates/game/roles/*.html`, `templates/game/_atlas_beats.html`, `templates/game/_end_screen.html`, `templates/shared/panes/*.html`)**: Role-isolated panels, 3-level Hint Ladder (`terminal_cmd` `hint`), 4P Review tokens (`review_token`), Concept Card reveals, and final Education report.

## 3. Database, WebSocket & Testing Strategy
- No duplicate session/event tables; Education state lives inside `GameSession.world_state` (`mission_type`, `puzzles['quiz']`, `sequence`) and `initial_state`.
- Automated tests cover question banks, skins invariance, sequential progression, role projections (`tests/test_education_mode.py`, `tests/test_education_skins.py`), custom generator safety (`tests/test_brief_additions.py`), replay determinism (`tests/test_replay_unit.py`), and CSP/XSS audits (`tests/test_security_static.py`).
