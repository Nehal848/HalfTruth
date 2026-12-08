# HalfTruth — MISSION: SYSTEM RESCUE Implementation Plan

## 1. Existing Components Reused
- **Models & DB:** `GameSession` (`world_state`, `initial_state`, `judge_token`, `difficulty`, `mode`, `started_at`, `expires_at`), `PlayerParticipant`, append-only hash-chained `GameEventLog`.
- **Multiplayer & Realtime:** `apps/game/consumers.py`, `apps/game/pipeline.py` (`select_for_update`, `client_seq` idempotency, broadcast fan-out), `apps/lobby/services.py`, `apps/game/presence.py`, `run_supervisor`, WebRTC voice (`voice.js`).
- **4P Environment & Clock:** `apps/game/environment.py` (Comms/Vault power split, reactor heat, cooling vents, Dead-Man Override) & `compute_duration_ms`.
- **Replay & Judge:** `apps/replay/engine.py`, `apps/replay/classify.py`, `apps/spectate/views.py`.

## 2. Shared Challenge Engine (`apps/game/rescue/`)
- `schemas.py`: `ChallengeDefinition` and `ChallengeResult` typed structures + schema validator enforcing strict separation between public/role clues and server-only `validation_rules` / `answer_key`.
- `bank.py`: Local JSON loader (`content/rescue/*.json`) for all 5 subjects (`networking`, `cybersecurity`, `python`, `biology`, `history`) with >=7 multi-type interactive challenges per subject (35+ total).
- `registry.py`: `ChallengeRegistry` indexing subject modules and `mixed` cross-subject selection.
- `validator.py`: Safe server-side solution validator across 5 interactive archetypes (`topology_connect`, `evidence_board`, `code_repair`, `diagram_hotspot`, `sequence_arrange`) with **zero `eval()`/`exec()`**.
- `engine.py`: Shared `ChallengeEngine`, `ChallengeProgressService`, `ChallengeHintService`, `ChallengeEventService`.
- `projector.py`: Strict role-whitelist state projection (`hacker`, `analyst`, `agent`, `coordinator`, read-only `judge`).
- `apps/game/puzzles/rescue.py`: Registered `RescuePuzzle` (`key="rescue"`) plugin integrated cleanly with `apps/game/puzzles/registry.py`, `rules.py`, and `pipeline.py`.

## 3. UI & Assets
- Zero third-party APIs or external CDNs. Local inline SVG diagrams (cell biology, network topology, facility maps) and scoped CSS (`static/css/rescue.css`).
- Role-specific workspaces integrated inside existing `templates/game/roles/*.html` and `static/js/halftruth/roles/*.js`.
