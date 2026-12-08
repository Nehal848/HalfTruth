# HalfTruth Education Guide

Education Mode (Atlas Expedition) turns a 3- or 4-player HalfTruth room into a cooperative learning mission where no single operator holds enough information to solve a gate alone.

## Preset Topics
- **Networking**
- **Cybersecurity**
- **Python**
- **Biology**
- **History**
- **Custom** (requires `QUESTION_GENERATOR_BACKEND` configured; defaults to `none` with `"Custom topics are not enabled on this server; pick a preset."`)

## Round Counts & Difficulty
- **Round Counts**: `3`, `5`, or `7` Knowledge Gates (`progress.required == rounds`), plus optional **Relaxed Classroom Mode** (2x gate time budget and zero hint time cost).
- **Role Information Split**:
  - **Analyst**: Sees the question stem / half-claim / definition / strict rule and topic glossary, never answer options or `answer_index`.
  - **Hacker**: Uses `terminal_cmd` (`hint`) to unlock staged clues / cipher shifts / sensor flags; never sees the question stem or options.
  - **Field Agent**: Sees answer plates / keypad / checkboxes (`quiz_submit`), never the Analyst prompt or `answer_index` before round closure.
  - **Coordinator (4P only)**: Balances reactor heat & power and spends `review_token` actions to remove wrong options without seeing `answer_index`.

## Replay & End Report
Completed Education sessions show team score, topic, difficulty, strikes, hints, 4P review tokens, concept cards, per-round breakdowns, and deterministic forensic replay from `initial_state`.
