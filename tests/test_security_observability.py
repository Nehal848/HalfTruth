"""Offline observability and proxy/throttle fail-closed security tests (T1, T4, T5, T12)."""

import json
import logging

from django.test import RequestFactory

from apps.core.logging import (
    JsonStructuredFormatter,
    TokenRedactingFilter,
    clear_log_context,
    redact_tokens,
    set_log_context,
)
from apps.core.prom_metrics import (
    ACTION_LATENCY_SECONDS,
    ACTIONS_TOTAL,
    BROADCAST_LATENCY_SECONDS,
    GAMES_ENDED_TOTAL,
    RATE_LIMITED_TOTAL,
    SUPERVISOR_SWEEP_DURATION_SECONDS,
    WS_CLOSES_TOTAL,
    WS_CONNECTIONS_ACTIVE,
    record_action_metric,
    record_broadcast_metric,
    record_game_ended,
    record_rate_limit,
    record_supervisor_sweep,
    render_prometheus_metrics,
    ws_connection_closed,
    ws_connection_opened,
)
from apps.core.ratelimit import client_ip_from_request, client_ip_from_scope
from apps.core.sentry import scrub_sentry_event
from apps.game.presence import reset_redis_pools
from apps.spectate.security import is_judge_throttled


def test_token_redacting_filter_and_json_formatter() -> None:
    """T1/T12: Structured JSON formatter includes context IDs and scrubs tokens/secrets/nicknames."""
    set_log_context(
        request_id="req-999",
        connection_id="ws-abc",
        session_id="sess-1",
        role="hacker",
        participant_id=42,
    )
    try:
        filt = TokenRedactingFilter()
        fmt = JsonStructuredFormatter()
        record = logging.LogRecord(
            name="apps.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=(
                "action_processed url=/spectate/ABC123/?token=SECRET_TOK "
                "Authorization=Bearer TOPSECRET auth_code=731 answer=4192 "
                "solution=2 nickname=SecretPlayer"
            ),
            args=(),
            exc_info=None,
        )
        record.duration_ms = 12.3456
        assert filt.filter(record)
        rendered = fmt.format(record)
        parsed = json.loads(rendered)

        assert parsed["level"] == "INFO"
        assert parsed["request_id"] == "req-999"
        assert parsed["connection_id"] == "ws-abc"
        assert parsed["session_id"] == "sess-1"
        assert parsed["role"] == "hacker"
        assert parsed["participant_id"] == "42"
        assert parsed["duration_ms"] == 12.346
        for leak in ("SECRET_TOK", "TOPSECRET", "731", "4192", "SecretPlayer"):
            assert leak not in rendered
        assert redact_tokens('{"judge_token":"JT_SECRET"}') == '{"judge_token":"[REDACTED]"}'
    finally:
        clear_log_context()


def test_sentry_scrubber_strips_headers_tokens_secrets_and_nicknames() -> None:
    """T1/T12: before_send removes headers, cookies, IPs, world_state, solutions, and nicknames."""
    dirty = {
        "user": {"id": 1, "ip_address": "203.0.113.5", "username": "Alice"},
        "request": {
            "cookies": {"sessionid": "SESS_COOKIE"},
            "headers": {
                "Authorization": "Bearer MY_AUTH",
                "Cookie": "csrftoken=123",
                "X-Metrics-Token": "PROM_SECRET",
                "Accept": "application/json",
            },
            "query_string": "token=JUDGE_SECRET&foo=bar",
            "env": {"REMOTE_ADDR": "203.0.113.5"},
        },
        "extra": {
            "world_state": {"puzzles": {}},
            "seed": 123456,
            "auth_code": "889",
            "answer": "9999",
            "nickname": "PlayerX",
        },
    }
    clean = scrub_sentry_event(dirty)
    raw = json.dumps(clean)
    for sensitive in (
        "SESS_COOKIE",
        "MY_AUTH",
        "PROM_SECRET",
        "JUDGE_SECRET",
        "203.0.113.5",
        "PlayerX",
        "889",
        "9999",
    ):
        assert sensitive not in raw
    assert clean["request"]["headers"]["Accept"] == "application/json"


def test_trusted_proxy_ip_extraction(settings) -> None:
    """T4: X-Forwarded-For is ignored when TRUSTED_PROXY_COUNT=0 and resolved right-to-left otherwise."""
    rf = RequestFactory()
    req = rf.get(
        "/", HTTP_X_FORWARDED_FOR="198.51.100.1, 203.0.113.9, 10.0.0.5", REMOTE_ADDR="127.0.0.1"
    )

    settings.TRUSTED_PROXY_COUNT = 0
    assert client_ip_from_request(req) == "127.0.0.1"

    settings.TRUSTED_PROXY_COUNT = 1
    assert client_ip_from_request(req) == "10.0.0.5"

    settings.TRUSTED_PROXY_COUNT = 2
    assert client_ip_from_request(req) == "203.0.113.9"

    scope = {
        "client": ("127.0.0.1", 55000),
        "headers": [(b"x-forwarded-for", b"198.51.100.7, 203.0.113.44")],
    }
    settings.TRUSTED_PROXY_COUNT = 0
    assert client_ip_from_scope(scope) == "127.0.0.1"
    settings.TRUSTED_PROXY_COUNT = 1
    assert client_ip_from_scope(scope) == "203.0.113.44"


def test_prometheus_metrics_labels_and_render() -> None:
    """T12: Prometheus metrics export cleanly without high-cardinality or PII labels."""
    forbidden = {"room_code", "session_id", "nickname", "ip", "participant_id", "token"}
    for collector in (
        ACTIONS_TOTAL,
        ACTION_LATENCY_SECONDS,
        BROADCAST_LATENCY_SECONDS,
        WS_CONNECTIONS_ACTIVE,
        WS_CLOSES_TOTAL,
        RATE_LIMITED_TOTAL,
        SUPERVISOR_SWEEP_DURATION_SECONDS,
        GAMES_ENDED_TOTAL,
    ):
        assert forbidden.isdisjoint(set(collector._labelnames))

    record_action_metric("4P", "terminal_cmd", "ok", 0.012)
    record_broadcast_metric("4P", 0.008)
    ws_connection_opened("game")
    ws_connection_closed("game", 1000)
    record_rate_limit("create")
    record_supervisor_sweep("expiry", 0.004)
    record_game_ended("3P", "WON", "completed")

    payload, ctype = render_prometheus_metrics()
    text = payload.decode("utf-8")
    assert "text/plain" in ctype
    assert "halftruth_actions_total" in text
    assert "halftruth_ws_closes_total" in text
    assert "halftruth_supervisor_sweep_duration_seconds" in text


def test_judge_throttle_fails_closed_when_redis_unreachable(settings) -> None:
    """T4/T5: Token brute-force throttle must fail CLOSED if Redis cannot be reached."""
    settings.REDIS_URL = "redis://127.0.0.1:6399/0"
    reset_redis_pools()
    try:
        assert is_judge_throttled("203.0.113.77") is True
    finally:
        reset_redis_pools()
