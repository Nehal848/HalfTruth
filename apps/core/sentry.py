"""Optional Sentry initialization with strict PII and game-secret scrubbing."""

from typing import Any

from apps.core.logging import redact_tokens

_SENSITIVE_HEADERS = frozenset(
    {"authorization", "cookie", "set-cookie", "x-judge-token", "x-metrics-token"}
)
_SENSITIVE_FIELDS = frozenset(
    {
        "token",
        "judge_token",
        "secret_key",
        "world_state",
        "initial_state",
        "seed",
        "auth_code",
        "answer",
        "solution",
        "nickname",
        "session_key",
        "host_session_key",
        "password",
    }
)


def _scrub_mapping(data: Any) -> Any:
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in _SENSITIVE_FIELDS or kl in _SENSITIVE_HEADERS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = _scrub_mapping(v)
        return cleaned
    if isinstance(data, list):
        return [_scrub_mapping(item) for item in data]
    if isinstance(data, str):
        return redact_tokens(data)
    return data


def scrub_sentry_event(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Strip headers, query tokens, IPs, nicknames, and game secrets before Sentry transmit."""
    _ = hint
    cleaned = _scrub_mapping(event)

    # Explicitly clear any IP / user block if attached
    cleaned.pop("user", None)
    req = cleaned.get("request")
    if isinstance(req, dict):
        req.pop("cookies", None)
        headers = req.get("headers")
        if isinstance(headers, dict):
            req["headers"] = {
                k: ("[REDACTED]" if k.lower() in _SENSITIVE_HEADERS else v)
                for k, v in headers.items()
            }
        qs = req.get("query_string")
        if isinstance(qs, str):
            req["query_string"] = redact_tokens(qs)
        elif isinstance(qs, list):
            req["query_string"] = [
                (k, "[REDACTED]" if str(k).lower() in ("token", "judge_token") else v)
                for k, v in qs
            ]
        env = req.get("env")
        if isinstance(env, dict):
            env.pop("REMOTE_ADDR", None)

    return cleaned


def init_sentry(dsn: str | None, *, traces_sample_rate: float = 0.0) -> bool:
    """Initialize Sentry SDK strictly when `dsn` is non-empty; zero-op otherwise."""
    clean_dsn = (dsn or "").strip()
    if not clean_dsn:
        return False

    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration
    from sentry_sdk.integrations.redis import RedisIntegration

    opts: dict[str, Any] = {
        "dsn": clean_dsn,
        "integrations": [DjangoIntegration(), RedisIntegration()],
        "send_default_pii": False,
        "traces_sample_rate": float(traces_sample_rate),
        "before_send": scrub_sentry_event,
    }
    sentry_sdk.init(**opts)
    return True
