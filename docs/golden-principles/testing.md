# GP-08: Testing Discipline

Every behaviour change ships with deterministic, fast, offline tests and passes golden regression checks.

## DO
- Add unit or integration tests in the same change for every bug fix, action, or endpoint.
- Keep default tests (`-m "not slow and not e2e and not chaos"`) deterministic with zero external network calls (use local JSON banks or fake generators).
- Run `tests/golden/` whenever touching generation, rules, projectors, routes, settings, or error codes.

## DON'T
- Never skip failing tests or delete golden snapshots to make CI pass.
- Never call live LLM/network APIs during unit tests.
