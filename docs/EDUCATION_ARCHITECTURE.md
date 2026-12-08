# Education Mode Architecture

Education Mode extends the existing HalfTruth server-authoritative pipeline rather than introducing separate models or socket consumers.

## Core Modules
- **`apps/game/models.py`**: Persists `mission_type`, `mode`, `difficulty`, `initial_state`, `world_state`, and `end_reason` on `GameSession`.
- **`apps/game/sequence.py`**: Generates and advances the sequential gate schedule (`build_schedule(rounds)` -> `quiz:0 .. quiz:(rounds-1)`) with per-gate deadlines (`round_expires_at_ms`).
- **`apps/game/puzzles/quiz.py` & `apps/game/education_rounds.py`**: Implements the `quiz` puzzle plugin across 6 asymmetric formats (`split_question`, `half_truth`, `decode_term`, `odd_one_out`, `match_pairs`, `order_chain`).
- **`apps/game/projector.py`**: Applies strict role-based projection filters so secret answer keys and cross-role fields are never serialized to players.
- **`apps/game/pipeline.py` & `apps/game/rules.py`**: Executes `quiz_submit`, `terminal_cmd` (`hint`), and `review_token` inside atomic database transactions with strike/hint/heat accounting and sequence checks.
- **`apps/game/skins_loader.py` & `apps/game/skins/*.json`**: Loads validated presentation skins per preset topic (`GENERIC_CLASSIC_SKIN` for custom topics) without altering Classic Wires or OTP solvability.
- **`apps/replay/engine.py`**: Reconstructs full Education timelines deterministically from logged events and stored `initial_state.quiz` without network calls.
