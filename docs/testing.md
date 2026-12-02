# HalfTruth Testing & Quality Gates

## Gate Matrix

| Gate | Command / Trigger | Enforces |
|---|---|---|
| Static Lint & Security | `ruff check .` (rules `E, F, I, UP, B, S`), `black --check .` | Style, bugbear, bandit-in-ruff checks |
| Type Checking | `mypy apps config` | Strict typing on critical modules |
| SAST & Secrets | `bandit -r apps config -c .bandit`, `gitleaks` (`.gitleaks.toml`) | Zero hardcoded secrets / unsafe calls |
| Dependency Supply Chain | `pip-audit -r requirements.lock` | Zero known CVEs against hash-pinned lockfile |
| Asset & XSS Static Audit | `pytest tests/test_security_static.py` | `MANIFEST.json` SHA-256 hashes, CDN-free HTML, zero XSS sinks (`xss_allowlist.json`), CSP & Origin gates |
| Client Unit Tests | `npm test` | Store, clock skew, backoff, reconnect codes, replay expansion |
| Observability Tests | `pytest tests/test_security_observability.py` | JSON formatting, PII/secret scrubbing, proxy IP extraction, fail-closed throttle |
| Hypothesis Property Fuzzing | `pytest tests/test_fuzz_and_property.py` | Arbitrary payloads, WS framing, nickname sanitization, `env.settle`, canonical hashes |
| Security & Reliability Integration | `pytest tests/test_security_http.py tests/test_security_ws.py tests/test_reliability.py tests/test_migration_safety.py` | CSP, fixation, rate limits, 4408/1012/1011, 200-cycle task leak test, query/byte budgets |
| Traffic Leak Audit | `pytest tests/test_traffic_leak_audit.py` | Zero secret/role leaks across 50 CI / 500 nightly seeds |
| Coverage Gate | `pytest --cov=apps --cov-report=json:coverage.json` + `scripts/check_coverage_thresholds.py` | `>= 85%` overall; `>= 90%` on `pipeline`, `projector`, `replay/engine`, `validator`, `environment`; `>= 85%` on consumers |
| Playwright E2E + Axe Accessibility | `.github/workflows/e2e.yml` (`pytest -m e2e`) | XSS corpus, CSP event listener, zero external calls, zero serious/critical `axe-core` violations, desktop/mobile screenshots |
| Nightly Stress, Chaos, Mutation & CVE Scan | `.github/workflows/nightly.yml` | 1,000-seed validator, 500-seed leak audit, 60s WS fuzzer (`tests/fuzz_ws.py`), `pytest -m chaos`, `mutmut`, Trivy container scan |
