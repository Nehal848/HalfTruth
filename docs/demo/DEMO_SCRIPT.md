# HalfTruth Demo Script, Cheat Sheet & Judge Q&A

Enable demo tooling locally by setting `DEMO_MODE=True` in `.env` (off by default; `/demo/` returns `404` when disabled).

## 1. Curated Demo Scenarios
- `3p_clean` — 3P Classic Easy (first-time walkthrough)
- `3p_strike` — 3P Classic Normal
- `4p_overheat` — 4P Coordinator mode (power/heat/vent/override mechanics)
- `education` — Education mode (`Networking`, 5 quiz rounds)

## 2. Presenter Flow
1. Open `http://localhost:8000/demo/` (or `POST /demo/create/` with `scenario=3p_clean`) to spin up an instant match with `BOT` teammates.
2. Open the returned `judge_url` in a second window to show the live 2×2 God View, answer key, and real-time latency metrics.
3. Play through `play_url` (or walk the audience through `hacker` -> `analyst` -> `agent`).
4. On completion, open **View replay** to demonstrate the hash-chained forensic timeline and integrity verification.

## 3. Judge Q&A Cheat Sheet
- **How do you prevent client cheating?** Every action passes through `process_action` in `apps/game/pipeline.py` inside a locked DB transaction, and `apps/game/projector.py` sends strictly whitelisted per-role projections.
- **What does the replay hash chain prove?** Each `GameEventLog` record hashes `prev_hash` + canonical JSON, proving tamper-evidence and internal consistency (not protection against an attacker who controls the entire database).
- **How are custom Education topics kept safe?** Behind `QuestionGenerator` (`QUESTION_GENERATOR_BACKEND`, default `none`), with topic length/character/safety filtering, host/IP rate limits, 24h caching, and unreviewed/AI-generated disclaimers.
