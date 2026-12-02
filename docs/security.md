# HalfTruth Security Architecture & Controls

This document details runtime hardening controls mapped to [threat-model.md](threat-model.md) (`T1`–`T12`).

## 1. Content Security Policy (CSP) & Zero-CDN Policy (`T7`, `T11`)

- Frontend JavaScript and CSS run **100% locally** without third-party CDNs:
  - Alpine.js `3.14.8` vendored at `static/vendor/alpine.min.js`.
  - Tailwind CSS compiled at build time (`Dockerfile` multi-stage CLI build) to `static/css/app.css`.
  - E2E accessibility engine (`axe-core` `4.10.2`) vendored at `tests/vendor/axe.min.js`.
  - Every artifact's SHA-256 is pinned in `static/vendor/MANIFEST.json` and enforced by `tests/test_security_static.py`.
- `apps.core.middleware.SecurityHeadersAndCSPMiddleware` attaches a unique cryptographic `csp_nonce` per request:
  - `default-src 'self'`
  - `script-src 'self' 'unsafe-eval' 'nonce-<request.csp_nonce>'`
  - `style-src 'self' 'unsafe-inline'`
  - `img-src 'self' data:`
  - `font-src 'self'`
  - `connect-src 'self' wss:` (plus `ws:` only when `DEBUG=True`)
  - `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`
  - `report-uri /csp-report/`
- Violations are collected by `@csrf_exempt @require_POST /csp-report/` (capped at 8 KB, rate-limited per IP, scrubbed before structured logging).

### Documented Residual Risk: `'unsafe-eval'` in `script-src`
An automated template census found **748 Alpine attributes** across templates, including **476 complex expressions** (ternary expressions, inline objects, nested member chains, and method calls with arguments) incompatible with Alpine's restricted CSP build without rewriting the majority of UI templates. Therefore standard Alpine (`3.14.8`) + `'unsafe-eval'` is retained intentionally and compensated by:
1. Complete elimination of `|safe`, `mark_safe`, `x-html`, `innerHTML`, `outerHTML`, `eval(`, and `new Function` verified on every build via `tests/xss_allowlist.json`.
2. Unicode NFKC normalization and control/bidi-character rejection on user-supplied nicknames (`_validate_nickname`).
3. Django `json_script` isolation (`|json_script`) for every structured bootstrap payload.

## 2. Session, Cookie & Transport Hardening (`T4`, `T5`, `T11`)

- `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Lax"`, `SESSION_COOKIE_AGE = 43200` (12h), `SESSION_SAVE_EVERY_REQUEST = False`.
- `CSRF_COOKIE_SAMESITE = "Lax"`, configurable `CSRF_TRUSTED_ORIGINS`.
- Production (`config/settings/prod.py`): `DEBUG = False`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`, `SECURE_SSL_REDIRECT = True`, `SECURE_HSTS_SECONDS = 31536000` (include subdomains + preload), `X_FRAME_OPTIONS = "DENY"`, `SECURE_REFERRER_POLICY = "same-origin"`, `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy`.
- **Session Fixation Protection:** `room_create` and new-participant `room_join` rotate the Django session ID via `request.session.cycle_key()` inside `transaction.atomic()` while atomically migrating active room memberships.
- **Server Header Removal:** Stripped in both `daphne --no-server-name` and ASGI `ServerHeaderStripperMiddleware`.

## 3. Rate Limiting & Abuse Controls (`T4`, `T5`, `T6`)

Implemented via atomic Redis Lua scripts in `apps/core/ratelimit.py` (`client_ip_from_request` / `client_ip_from_scope` ignore `X-Forwarded-For` unless `TRUSTED_PROXY_COUNT > 0`):

| Endpoint / Operation | Default Limit | Failure Mode on Redis Down |
|---|---|---|
| `POST /room/create/` | `10 / hour / IP` and `<= 3` active rooms / IP | Fail-open |
| `POST /room/join/` | `30 / 10m / IP`, `8` unknown-room lookups `/ 10m / IP` | Fail-open |
| `POST /room/<code>/{role,ready,start}/` | `60 / min / Django session` | Fail-open |
| `POST /csp-report/` | `60 / min / IP`, `8 KB` max body | Fail-open |
| Judge / Replay token failure (`is_judge_throttled`) | `10 / 300s / IP` -> `429` / WS `4429` | **Fail-CLOSED** (`True`) |
| WebSocket connects (all endpoints) | `20` concurrent / IP, `10` new `/ min / IP` -> `4429` | Fail-open |
| Player gameplay actions | `20 / s` per WS; `set_power` `400 ms` min interval | In-process |

## 4. WebSocket CSWSH & Frame Validation (`T2`, `T3`, `T6`)

- `config.asgi.StrictOriginValidatorMiddleware` rejects missing, `"null"`, non-HTTP(S), or cross-origin WebSocket upgrades immediately with `4403` before hitting Redis or consumer code.
- `apps.core.ws.parse_ws_json_frame` enforces text-only UTF-8 frames `<= 8192` bytes, valid JSON `dict`, container depth `<= 6`, keys/dict `<= 32`, and string length `<= 512`.

## 5. Observability & Secret Hygiene (`T1`, `T12`)

- `/metrics` returns `404` unless authenticated as `is_staff` OR carrying a constant-time verified `X-Metrics-Token` matching `METRICS_AUTH_TOKEN`.
- Structured JSON logs (`apps.core.logging.JsonStructuredFormatter`) and optional Sentry (`apps.core.sentry`) scrub URLs, headers, tokens, secrets, solutions, auth codes, and player nicknames.
