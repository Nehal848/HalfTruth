# Security Posture (`SECURITY.md`)

- **Asymmetric State Protection:** Strict per-role projectors + `tests/test_traffic_leak_audit.py` + `tests/test_system_rescue.py` forbid secret leakage.
- **Zero Code Execution:** System Rescue `code_repair` validates line IDs, patch IDs, and deterministic traces statically—never `eval()` or `exec()`.
- **CSP & XSS Defense:** Nonce-per-request CSP (`apps/core/middleware.py`), zero external CDNs, `x-text` enforcement, verified by `tests/test_security_static.py`.
- **WebSocket & HTTP Hardening:** `AllowedHostsOriginValidator`, strict frame bounds (`apps/core/ws.py`), token-gated read-only `SpectatorConsumer`, CSRF protection, and Redis IP/session rate limiting.
- **Supply Chain & SAST:** Non-root Docker user (`USER app`), `--require-hashes -r requirements.lock`, SHA-256 pinned Tailwind CLI, `ruff` (`S` rules), `bandit`, `pip-audit`, and `gitleaks`.
