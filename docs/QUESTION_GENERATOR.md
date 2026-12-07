# Custom Topic Question Generator

`apps/game/quiz_generator.py` defines the server-side `QuestionGenerator` abstraction used when custom topics are enabled.

## Default Configuration
- `QUESTION_GENERATOR_BACKEND=none` (default in `config/settings/base.py`).
- When disabled, `get_question_generator()` returns `DisabledQuestionGenerator`, which raises `QuestionGenerationError("Custom topics are not enabled on this server; pick a preset.")` without making outbound API calls.

## Validation & Safety Guards
- `normalize_and_validate_topic(raw_topic)` enforces NFKC normalization, `1..40` characters, safe character whitelist, and rejection of harmful topics (`weapon`, `explosive`, `fentanyl`, `self-harm`, etc.).
- `filter_safe_valid_questions(items, topic)` caps requests (`MAX_QUESTIONS_PER_REQUEST = 20`), enforces `validate_question`, runs harmful-content checks, and forces `"source": "generated"` and `"reviewed": false`.
- API keys remain strictly server-side in environment variables and are never exposed or logged.

## Lobby Preview Endpoints (`apps/lobby/views.py`)
- `GET /room/<code>/quiz-preview/`
- `POST /room/<code>/quiz/regenerate/`
- `POST /room/<code>/quiz/remove/<question_id>/`

All three enforce host session authorization and CSRF protection. Accepted questions are frozen into `initial_state` at game start so replay never invokes an external generator.
