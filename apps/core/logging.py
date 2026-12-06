"""Structured JSON logging context, formatter, and secret/PII redacting filter."""

import contextvars
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_REQUEST_ID_VAR: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ht_request_id", default=None
)
_CONNECTION_ID_VAR: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ht_connection_id", default=None
)
_SESSION_ID_VAR: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ht_session_id", default=None
)
_ROLE_VAR: contextvars.ContextVar[str | None] = contextvars.ContextVar("ht_role", default=None)
_PARTICIPANT_ID_VAR: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ht_participant_id", default=None
)

_TOKEN_QS_RE = re.compile(r"([?&](?:token|judge_token)=)[^&\s\"']+", re.IGNORECASE)
_BEARER_RE = re.compile(r"\b(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"\b(token|judge_token|x-metrics-token|authorization|cookie|set-cookie|"
    r"secret_key|auth_code|answer|solution|nickname)"
    r"(\s*[:=]\s*)(?!\[REDACTED\])([^\s,;\"'}\]]+)",
    re.IGNORECASE,
)
_JSON_SECRET_RE = re.compile(
    r'("?(?:token|judge_token|x-metrics-token|authorization|cookie|set-cookie|'
    r'secret_key|auth_code|answer|solution|nickname)"?\s*:\s*")([^"]*)(")',
    re.IGNORECASE,
)
_EVENT_PREFIX_RE = re.compile(r"^([a-z][a-z0-9_]{1,48})(?:\s|$)")


def set_log_context(
    *,
    request_id: str | None = None,
    connection_id: str | None = None,
    session_id: Any = None,
    role: str | None = None,
    participant_id: Any = None,
) -> None:
    """Bind request/WS correlation fields into ContextVars for structured logging."""
    if request_id is not None:
        _REQUEST_ID_VAR.set(str(request_id))
    if connection_id is not None:
        _CONNECTION_ID_VAR.set(str(connection_id))
    if session_id is not None:
        _SESSION_ID_VAR.set(str(session_id))
    if role is not None:
        _ROLE_VAR.set(str(role))
    if participant_id is not None:
        _PARTICIPANT_ID_VAR.set(str(participant_id))


def clear_log_context() -> None:
    """Clear correlation ContextVars at the end of a request or connection."""
    _REQUEST_ID_VAR.set(None)
    _CONNECTION_ID_VAR.set(None)
    _SESSION_ID_VAR.set(None)
    _ROLE_VAR.set(None)
    _PARTICIPANT_ID_VAR.set(None)


def get_log_context() -> dict[str, str]:
    """Return currently bound non-empty correlation fields."""
    ctx: dict[str, str] = {}
    for name, var in (
        ("request_id", _REQUEST_ID_VAR),
        ("connection_id", _CONNECTION_ID_VAR),
        ("session_id", _SESSION_ID_VAR),
        ("role", _ROLE_VAR),
        ("participant_id", _PARTICIPANT_ID_VAR),
    ):
        val = var.get()
        if val:
            ctx[name] = val
    return ctx


def redact_tokens(text: str) -> str:
    """Replace tokens, cookies, answers, auth codes, and nicknames with [REDACTED]."""
    out = _TOKEN_QS_RE.sub(r"\1[REDACTED]", text)
    out = _BEARER_RE.sub(r"\1[REDACTED]", out)
    out = _JSON_SECRET_RE.sub(r"\1[REDACTED]\3", out)
    out = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", out)
    return out


class TokenRedactingFilter(logging.Filter):
    """Logging filter that strips secrets/PII from formatted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_tokens(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except (AttributeError, TypeError, ValueError):
            return True
        return True


class JsonStructuredFormatter(logging.Formatter):
    """Single-line JSON structured formatter enriching records with ContextVars and timing."""

    def format(self, record: logging.LogRecord) -> str:
        raw_message = redact_tokens(record.getMessage())
        event_name = getattr(record, "event", None)
        if not event_name:
            m = _EVENT_PREFIX_RE.match(raw_message)
            event_name = m.group(1) if m else "log"

        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": event_name,
            "message": raw_message,
        }
        payload.update(get_log_context())

        duration_ms = getattr(record, "duration_ms", None)
        if duration_ms is not None:
            payload["duration_ms"] = round(float(duration_ms), 3)

        if record.exc_info:
            payload["exc"] = redact_tokens(self.formatException(record.exc_info))

        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
