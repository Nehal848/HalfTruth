"""TTL-based Redis presence counter and stale-connection helpers."""

from __future__ import annotations

import builtins
import contextlib
import fnmatch
import threading
import time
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


_MEMORY_LOCK = threading.Lock()
_MEMORY_KV: dict[str, tuple[Any, float | None]] = {}


class _InMemoryPipeline:
    def __init__(self, client: _InMemoryRedisClient) -> None:
        self._client = client
        self._ops: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def __getattr__(self, name: str) -> Any:
        def _queued(*args: Any, **kwargs: Any) -> _InMemoryPipeline:
            self._ops.append((name, args, kwargs))
            return self

        return _queued

    def execute(self) -> list[Any]:
        results = []
        for name, args, kwargs in self._ops:
            results.append(getattr(self._client, name)(*args, **kwargs))
        self._ops.clear()
        return results


class _InMemoryRedisClient:
    """Thread-safe minimal Redis client for local dev when REDIS_URL=memory://."""

    def _prune(self, key: str) -> None:
        entry = _MEMORY_KV.get(key)
        if entry is not None and entry[1] is not None and time.monotonic() >= entry[1]:
            _MEMORY_KV.pop(key, None)

    def ping(self) -> bool:
        return True

    def close(self) -> None:
        return None

    def pipeline(self) -> _InMemoryPipeline:
        return _InMemoryPipeline(self)

    def get(self, key: str) -> Any:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            return None if entry is None else entry[0]

    def set(self, key: str, value: Any, ex: int | float | None = None, nx: bool = False) -> bool:
        with _MEMORY_LOCK:
            self._prune(key)
            if nx and key in _MEMORY_KV:
                return False
            exp = None if ex is None else time.monotonic() + float(ex)
            _MEMORY_KV[key] = (str(value), exp)
            return True

    def setex(self, key: str, seconds: int | float, value: Any) -> bool:
        return self.set(key, value, ex=seconds)

    def delete(self, *keys: str) -> int:
        with _MEMORY_LOCK:
            removed = 0
            for key in keys:
                if key in _MEMORY_KV:
                    del _MEMORY_KV[key]
                    removed += 1
            return removed

    def exists(self, *keys: str) -> int:
        with _MEMORY_LOCK:
            cnt = 0
            for key in keys:
                self._prune(key)
                if key in _MEMORY_KV:
                    cnt += 1
            return cnt

    def expire(self, key: str, seconds: int | float) -> bool:
        with _MEMORY_LOCK:
            self._prune(key)
            if key not in _MEMORY_KV:
                return False
            val, _ = _MEMORY_KV[key]
            _MEMORY_KV[key] = (val, time.monotonic() + float(seconds))
            return True

    def ttl(self, key: str) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            if entry is None:
                return -2
            if entry[1] is None:
                return -1
            return max(0, int(entry[1] - time.monotonic()))

    def incr(self, key: str, amount: int = 1) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            cur = int(entry[0]) if entry is not None else 0
            nxt = cur + amount
            exp = entry[1] if entry is not None else None
            _MEMORY_KV[key] = (str(nxt), exp)
            return nxt

    def decr(self, key: str, amount: int = 1) -> int:
        return self.incr(key, -amount)

    def sadd(self, key: str, *values: Any) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            cur = set(entry[0]) if entry is not None and isinstance(entry[0], set) else set()
            before = len(cur)
            cur.update(str(v) for v in values)
            _MEMORY_KV[key] = (cur, entry[1] if entry is not None else None)
            return len(cur) - before

    def srem(self, key: str, *values: Any) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            if entry is None or not isinstance(entry[0], set):
                return 0
            before = len(entry[0])
            for v in values:
                entry[0].discard(str(v))
            return before - len(entry[0])

    def scard(self, key: str) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            return len(entry[0]) if entry is not None and isinstance(entry[0], set) else 0

    def smembers(self, key: str) -> builtins.set[str]:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            return set(entry[0]) if entry is not None and isinstance(entry[0], set) else set()

    def lpush(self, key: str, *values: Any) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            cur = list(entry[0]) if entry is not None and isinstance(entry[0], list) else []
            for v in values:
                cur.insert(0, str(v))
            _MEMORY_KV[key] = (cur, entry[1] if entry is not None else None)
            return len(cur)

    def ltrim(self, key: str, start: int, end: int) -> bool:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            if entry is None or not isinstance(entry[0], list):
                return True
            lst = entry[0]
            stop = len(lst) if end == -1 else end + 1
            _MEMORY_KV[key] = (lst[start:stop], entry[1])
            return True

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            if entry is None or not isinstance(entry[0], list):
                return []
            lst = entry[0]
            stop = len(lst) if end == -1 else end + 1
            return list(lst[start:stop])

    def scan_iter(self, match: str = "*") -> list[str]:
        with _MEMORY_LOCK:
            for k in list(_MEMORY_KV.keys()):
                self._prune(k)
            return [k for k in _MEMORY_KV if fnmatch.fnmatchcase(k, match)]

    def zadd(self, key: str, mapping: dict[str, float], xx: bool = False) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            zset: dict[str, float] = (
                dict(entry[0]) if entry is not None and isinstance(entry[0], dict) else {}
            )
            added = 0
            for member, score in mapping.items():
                m = str(member)
                if xx and m not in zset:
                    continue
                if m not in zset:
                    added += 1
                zset[m] = float(score)
            _MEMORY_KV[key] = (zset, entry[1] if entry is not None else None)
            return added

    def zrem(self, key: str, *members: Any) -> int:
        with _MEMORY_LOCK:
            self._prune(key)
            entry = _MEMORY_KV.get(key)
            if entry is None or not isinstance(entry[0], dict):
                return 0
            removed = 0
            for m in members:
                if str(m) in entry[0]:
                    del entry[0][str(m)]
                    removed += 1
            return removed

    def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        keys = [str(k) for k in keys_and_args[:numkeys]]
        args = [str(a) for a in keys_and_args[numkeys:]]
        key = keys[0]

        if "INCR" in script and "TTL" in script:
            window_s = int(args[0])
            with _MEMORY_LOCK:
                self._prune(key)
                entry = _MEMORY_KV.get(key)
                count = (int(entry[0]) if entry is not None else 0) + 1
                exp = (
                    entry[1]
                    if entry is not None and entry[1] is not None
                    else time.monotonic() + window_s
                )
                _MEMORY_KV[key] = (str(count), exp)
                ttl = max(1, int(exp - time.monotonic()))
                return [count, ttl]

        if "HMGET" in script and "tokens" in script:
            capacity = float(args[0])
            refill_per_sec = float(args[1])
            requested = float(args[2])
            now_s = float(args[3])
            ttl_s = int(args[4])
            with _MEMORY_LOCK:
                self._prune(key)
                entry = _MEMORY_KV.get(key)
                if entry is None or not isinstance(entry[0], dict):
                    tokens = capacity
                    last_ts = now_s
                else:
                    tokens = float(entry[0].get("tokens", capacity))
                    last_ts = float(entry[0].get("ts", now_s))
                    elapsed = max(0.0, now_s - last_ts)
                    tokens = min(capacity, tokens + elapsed * refill_per_sec)
                    last_ts = now_s
                allowed = 0
                retry_after = 0
                if tokens >= requested:
                    tokens -= requested
                    allowed = 1
                else:
                    deficit = requested - tokens
                    retry_after = (
                        int(-(-deficit // refill_per_sec)) if refill_per_sec > 0 else ttl_s
                    )
                _MEMORY_KV[key] = (
                    {"tokens": tokens, "ts": last_ts},
                    time.monotonic() + ttl_s,
                )
                return [allowed, int(tokens), retry_after]

        if "ZREMRANGEBYSCORE" in script and "ZCARD" in script:
            now_s = float(args[0])
            exp_s = float(args[1])
            max_conn = int(args[2])
            conn_id = args[3]
            ttl_s = int(args[4])
            with _MEMORY_LOCK:
                self._prune(key)
                entry = _MEMORY_KV.get(key)
                zset: dict[str, float] = (
                    dict(entry[0]) if entry is not None and isinstance(entry[0], dict) else {}
                )
                zset = {m: sc for m, sc in zset.items() if sc > now_s}
                if len(zset) >= max_conn:
                    _MEMORY_KV[key] = (zset, time.monotonic() + ttl_s)
                    return [0, len(zset)]
                zset[conn_id] = exp_s
                _MEMORY_KV[key] = (zset, time.monotonic() + ttl_s)
                return [1, len(zset)]

        raise NotImplementedError("Unsupported Lua script in _InMemoryRedisClient")


def get_redis_client() -> Any:
    """Return a short-timeout pooled Redis client configured from settings.REDIS_URL."""
    if str(getattr(settings, "REDIS_URL", "")).startswith("memory://"):
        return _InMemoryRedisClient()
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
