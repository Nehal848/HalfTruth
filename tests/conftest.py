"""Pytest configuration and shared fixtures."""

import os

import pytest


@pytest.fixture(autouse=True)
def _enforce_async_safety_flag(monkeypatch):
    """Ensure Django never bypasses async safety checks during tests."""
    monkeypatch.setenv("DJANGO_ALLOW_ASYNC_UNSAFE", "false")


@pytest.fixture(autouse=True)
def _optional_in_memory_channel_layer(settings):
    """Allow an explicit in-memory channel layer fallback when Redis is unavailable locally."""
    if os.environ.get("USE_IN_MEMORY_CHANNEL_LAYER") == "1":
        settings.CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer",
            }
        }


def _cleanup_ratelimit_keys() -> None:
    redis_url = str(os.environ.get("REDIS_URL", ""))
    if os.environ.get("USE_IN_MEMORY_CHANNEL_LAYER") == "1" and not redis_url.startswith(
        "memory://"
    ):
        return
    try:
        from apps.game.presence import get_redis_client

        client = get_redis_client()
    except Exception:
        return
    try:
        for pat in (
            "halftruth:rl:*",
            "halftruth:ip_rooms:*",
            "halftruth:ws_conn:*",
            "halftruth:ws_rate:*",
        ):
            keys = list(client.scan_iter(match=pat))
            if keys:
                client.delete(*keys)
    except Exception:
        pass
    finally:
        client.close()


@pytest.fixture(autouse=True)
def _reset_ratelimit_state():
    """Clear per-IP/session rate-limit Redis buckets around each test (best-effort)."""
    _cleanup_ratelimit_keys()
    yield
    _cleanup_ratelimit_keys()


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
