"""TTL-based Redis presence counter and stale-connection helpers."""

import contextlib
from datetime import datetime, timedelta
from typing import Any

import redis
from django.conf import settings
from django.utils import timezone

from apps.game.models import GameSession, PlayerParticipant

CONN_KEY_PREFIX = "halftruth:conn:"
CONN_TTL_SECONDS = 30
SUPERVISOR_HEARTBEAT_KEY = "halftruth:supervisor:heartbeat"
SUPERVISOR_HEARTBEAT_TTL_SECONDS = 10

_REDIS_POOLS: dict[tuple[str, float, float], redis.ConnectionPool] = {}


def get_redis_pool(
    url: str | None = None,
    *,
    connect_timeout: float = 2.0,
    socket_timeout: float = 2.0,
) -> redis.ConnectionPool:
    """Return a cached reconnectable Redis ConnectionPool keyed by URL & timeouts."""
    target_url = str(url or settings.REDIS_URL)
    key = (target_url, float(connect_timeout), float(socket_timeout))
    pool = _REDIS_POOLS.get(key)
    if pool is None:
        pool = redis.ConnectionPool.from_url(
            target_url,
            socket_connect_timeout=connect_timeout,
            socket_timeout=socket_timeout,
            retry_on_timeout=True,
            health_check_interval=15,
            max_connections=64,
            decode_responses=True,
        )
        _REDIS_POOLS[key] = pool
    return pool


def reset_redis_pools() -> None:
    """Disconnect all cached Redis pools cleanly (useful in tests or shutdown)."""
    for pool in list(_REDIS_POOLS.values()):
        with contextlib.suppress(Exception):
            pool.disconnect()
    _REDIS_POOLS.clear()


def get_redis_client() -> Any:
    """Return a short-timeout pooled Redis client configured from settings.REDIS_URL."""
    return redis.Redis(connection_pool=get_redis_pool())


def conn_key(participant_id: int) -> str:
    return f"{CONN_KEY_PREFIX}{participant_id}"


def increment_connection(participant_id: int) -> int:
    """Increment participant's active connection count with a 30s TTL."""
    client = None
    try:
        client = get_redis_client()
        key = conn_key(participant_id)
        count = int(client.incr(key))
        client.expire(key, CONN_TTL_SECONDS)
        return count
    except redis.RedisError:
        return 1
    finally:
        if client is not None:
            client.close()


def refresh_connection(participant_id: int) -> None:
    """Refresh the 30s TTL on the participant's connection counter."""
    client = None
    try:
        client = get_redis_client()
        key = conn_key(participant_id)
        if not client.expire(key, CONN_TTL_SECONDS):
            client.set(key, "1", ex=CONN_TTL_SECONDS)
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()


def decrement_connection(participant_id: int) -> int:
    """Decrement participant's active connection count, deleting key at <= 0."""
    client = None
    try:
        client = get_redis_client()
        key = conn_key(participant_id)
        val = int(client.decr(key))
        if val <= 0:
            client.delete(key)
            return 0
        client.expire(key, CONN_TTL_SECONDS)
        return val
    except redis.RedisError:
        return 0
    finally:
        if client is not None:
            client.close()


def clear_connection(participant_id: int) -> None:
    """Delete a participant's connection key (used when reconciling stale presence)."""
    client = None
    try:
        client = get_redis_client()
        client.delete(conn_key(participant_id))
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()


def get_connection_count(participant_id: int) -> int:
    """Return the active Redis connection count for a participant (0 if expired/missing)."""
    client = None
    try:
        client = get_redis_client()
        raw = client.get(conn_key(participant_id))
        return max(0, int(raw)) if raw is not None else 0
    except (redis.RedisError, ValueError):
        return 0
    finally:
        if client is not None:
            client.close()


def is_participant_connected(
    participant: PlayerParticipant,
    now: datetime | None = None,
) -> bool:
    """Return True if Redis count > 0 or last_seen is within PRESENCE_STALE_SECONDS."""
    if get_connection_count(participant.id) > 0:
        return True
    current = timezone.now() if now is None else now
    cutoff = current - timedelta(seconds=settings.PRESENCE_STALE_SECONDS)
    return participant.last_seen >= cutoff


def build_players_presence(
    game_session: GameSession,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build presence payload list with optional last_seen_age_s."""
    current = timezone.now() if now is None else now
    return [
        {
            "id": p.id,
            "nickname": p.nickname,
            "role": p.role,
            "connected": p.connected,
            "last_seen_age_s": max(0, int((current - p.last_seen).total_seconds())),
            "is_host": p.session_key == game_session.host_session_key,
        }
        for p in game_session.participants.all().order_by("joined_at")
    ]
