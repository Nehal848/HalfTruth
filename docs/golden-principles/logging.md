# GP-10: Structured Redacted Logging

Logs must be machine-parseable (`LOG_FORMAT=json`) and never leak secrets, tokens, or PII beyond player nicknames.

## DO
- Log structured fields (`request_id`, `room_code`, `event`, `duration_ms`) via `apps/core/logging.py`.
- Redact judge tokens, session keys, CSRF tokens, and `SECRET_KEY` from logs and error messages.
- Monitor `/metrics` (`prometheus-client`) and Redis turnaround keys for latency anomalies.

## DON'T
- Never print `os.environ`, `.env` contents, auth tokens, or raw `world_state["secrets"]` in logs or stdout.
