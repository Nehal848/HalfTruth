"""Pytest configuration and shared fixtures."""

import os

import pytest


@pytest.fixture(autouse=True)
def _enforce_async_safety_flag(monkeypatch):
    """Ensure Django never bypasses async safety checks during tests."""
    monkeypatch.delenv("DJANGO_ALLOW_ASYNC_UNSAFE", raising=False)


@pytest.fixture(autouse=True)
def _optional_in_memory_channel_layer(settings):
    """Allow an explicit in-memory channel layer fallback when Redis is unavailable locally."""
    if os.environ.get("USE_IN_MEMORY_CHANNEL_LAYER") == "1":
        settings.CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer",
            }
        }


_RATELIMIT_KEY_PATTERNS = (
    "halftruth:rl:*",
    "halftruth:ip_rooms:*",
    "halftruth:ws_conn:*",
    "halftruth:ws_rate:*",
    "halftruth:replay_rl:*",
    "halftruth:judge_fail:*",
    "halftruth:conn:*",
    "halftruth:spec:*",
    "halftruth:metrics:*",
)


def _cleanup_ratelimit_keys() -> None:
    redis_url = str(os.environ.get("REDIS_URL", ""))
    if os.environ.get("USE_IN_MEMORY_CHANNEL_LAYER") == "1" and not redis_url.startswith(
        "memory://"
    ):
        return
    client = None
    try:
        if redis_url.startswith("memory://"):
            from apps.game.presence import get_redis_client

            client = get_redis_client()
        elif redis_url:
            import redis

            client = redis.Redis.from_url(
                redis_url,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
                decode_responses=True,
            )
        else:
            from apps.game.presence import get_redis_client

            client = get_redis_client()
        for pat in _RATELIMIT_KEY_PATTERNS:
            keys = list(client.scan_iter(match=pat))
            if keys:
                client.delete(*keys)
    except Exception:
        pass
    finally:
        if client is not None:
            client.close()


@pytest.fixture(autouse=True)
def _reset_ratelimit_state():
    """Clear per-IP/session rate-limit Redis buckets around each test (best-effort)."""
    _cleanup_ratelimit_keys()
    yield
    _cleanup_ratelimit_keys()


@pytest.fixture(autouse=True, scope="session")
def _close_db_connections_on_session_end():
    """Close lingering DB connections before pytest-django tears down test_halftruth."""
    yield
    from django.db import connections

    connections.close_all()


def pytest_collection_modifyitems(config, items):
    """Exclude @pytest.mark.e2e and @pytest.mark.chaos unless explicitly requested."""
    markexpr = config.getoption("-m") or ""
    include_e2e = "e2e" in markexpr or os.environ.get("RUN_E2E") == "1"
    include_chaos = "chaos" in markexpr or os.environ.get("RUN_CHAOS") == "1"
    if include_e2e and include_chaos:
        return

    kept = []
    deselected = []
    for item in items:
        if ("e2e" in item.keywords and not include_e2e) or (
            "chaos" in item.keywords and not include_chaos
        ):
            deselected.append(item)
        else:
            kept.append(item)

    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept
