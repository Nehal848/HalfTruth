# Load Testing Runbook

- Harness location: `loadtest/` (async HTTP + WebSocket flood/playthrough driver).
- Reference documentation: [docs/loadtest.md](../loadtest.md).
- SLO gate evaluator tested in [tests/test_security_static.py](../../tests/test_security_static.py) (`evaluate_slos`).
- Hot SQL query index verification: `python scripts/explain_hot_queries.py` (or `make explain`).
