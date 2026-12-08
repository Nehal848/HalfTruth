# GP-03: Pure Determinism

Given the same seed, mission config, and ordered `GameEventLog`, pure L1 domain logic must produce bit-identical states and hashes.

## DO
- Accept `rng: random.Random` and `ctx: ActionContext` (`now_ms`, `started_ms`) as explicit arguments in `apps/game/puzzles/`, `apps/game/rescue/`, `rules.py`, and `environment.py`.
- Serialize hashes using `apps/game/canonical.py::canonical_json` + `sha256_hex`.
- Deep-copy or return fresh dicts from `apply()` without mutating inputs in place.

## DON'T
- Never call `random.choice()`, `random.randint()`, `time.time()`, `datetime.now()`, or `uuid.uuid4()` in L1 domain modules.
- Never rely on Python dict insertion order when hashing without `sort_keys=True`.
