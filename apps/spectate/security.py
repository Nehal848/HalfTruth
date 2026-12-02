"""Per-IP failed-attempt throttling for judge/spectator token checks."""

import redis
from django.conf import settings

from apps.core.ratelimit import client_ip_from_request, client_ip_from_scope
from apps.game.presence import get_redis_client

FAIL_KEY_PREFIX = "halftruth:judge_fail:"


def is_judge_throttled(ip: str) -> bool:
    """Return True if `ip` is throttled; fails CLOSED if Redis is unreachable."""
    client = None
    try:
        client = get_redis_client()
        raw = client.get(f"{FAIL_KEY_PREFIX}{ip}")
        count = int(raw) if raw is not None else 0
        return count >= int(settings.JUDGE_FAILED_ATTEMPTS_LIMIT)
    except (redis.RedisError, ValueError, TypeError):
        return True
    finally:
        if client is not None:
            client.close()


def record_judge_failure(ip: str) -> int:
    """Increment failed judge token attempts for `ip` with window expiry."""
    client = None
    try:
        client = get_redis_client()
        key = f"{FAIL_KEY_PREFIX}{ip}"
        window = int(settings.JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS)
        count = int(client.incr(key))
        if count == 1:
            client.expire(key, window)
        return count
    except redis.RedisError:
        return 0
    finally:
        if client is not None:
            client.close()


__all__ = [
    "FAIL_KEY_PREFIX",
    "client_ip_from_request",
    "client_ip_from_scope",
    "is_judge_throttled",
    "record_judge_failure",
]
