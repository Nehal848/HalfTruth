"""Centralized Redis-backed rate limiting, Lua token bucket, and trusted proxy IP helpers."""

import ipaddress
import time
import uuid
from dataclasses import dataclass
from typing import Any

import redis
from django.conf import settings
from django.http import HttpRequest

from apps.core.prom_metrics import record_rate_limit
from apps.game.presence import get_redis_client

RATE_PREFIX = "halftruth:rl:"
IP_ROOMS_PREFIX = "halftruth:ip_rooms:"
WS_CONNS_PREFIX = "halftruth:ws_conn:"
WS_RATE_PREFIX = "halftruth:ws_rate:"

# Atomic fixed-window counter: increments key and sets TTL on first hit.
_FIXED_WINDOW_LUA = """
local count = redis.call("INCR", KEYS[1])
if count == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call("TTL", KEYS[1])
if ttl < 0 then
    ttl = tonumber(ARGV[1])
    redis.call("EXPIRE", KEYS[1], ttl)
end
return {count, ttl}
"""

# Atomic Redis rate-limiter bucket (float count stored with hash {tokens, ts}).
_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_per_sec = tonumber(ARGV[2])
local requested = tonumber(ARGV[3])
local now_s = tonumber(ARGV[4])
local ttl_s = tonumber(ARGV[5])

local data = redis.call("HMGET", key, "tokens", "ts")
local tokens = tonumber(data[1])
local last_ts = tonumber(data[2])
if tokens == nil or last_ts == nil then
    tokens = capacity
    last_ts = now_s
else
    local elapsed = math.max(0, now_s - last_ts)
    tokens = math.min(capacity, tokens + elapsed * refill_per_sec)
    last_ts = now_s
end

local allowed = 0
local retry_after = 0
if tokens >= requested then
    tokens = tokens - requested
    allowed = 1
else
    local deficit = requested - tokens
    if refill_per_sec > 0 then
        retry_after = math.ceil(deficit / refill_per_sec)
    else
        retry_after = ttl_s
    end
end

redis.call("HSET", key, "tokens", tostring(tokens), "ts", tostring(last_ts))
redis.call("EXPIRE", key, ttl_s)
return {allowed, math.floor(tokens), retry_after}
"""

# Atomic ZSET concurrent WS tracker per IP (entries expire automatically on timeout).
_WS_ACQUIRE_LUA = """
local key = KEYS[1]
local now_s = tonumber(ARGV[1])
local exp_s = tonumber(ARGV[2])
local max_conn = tonumber(ARGV[3])
local conn_id = ARGV[4]
local ttl_s = tonumber(ARGV[5])

redis.call("ZREMRANGEBYSCORE", key, "-inf", now_s)
local current = redis.call("ZCARD", key)
if current >= max_conn then
    return {0, current}
end
redis.call("ZADD", key, exp_s, conn_id)
redis.call("EXPIRE", key, ttl_s)
return {1, current + 1}
"""

WS_CONN_ENTRY_TTL_SECONDS = 120


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a rate-limit check."""

    allowed: bool
    remaining: int
    retry_after: int
    count: int = 0


def _normalize_ip(raw: str) -> str | None:
    candidate = raw.strip()
    if not candidate:
        return None
    # Handle bracketed IPv6 [::1]:port or ip:port cleanly if forwarded by a proxy
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1 and "." in candidate:
        candidate = candidate.split(":", 1)[0]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _resolve_trusted_ip(peer_ip: str, xff_header: str) -> str:
    """Resolve client IP honouring settings.TRUSTED_PROXY_COUNT (default 0 ignores XFF)."""
    trusted_proxies = max(0, int(getattr(settings, "TRUSTED_PROXY_COUNT", 0)))
    normalized_peer = _normalize_ip(peer_ip) or (peer_ip.strip() or "unknown")
    if trusted_proxies <= 0 or not xff_header:
        return normalized_peer

    parts = [p.strip() for p in xff_header.split(",") if p.strip()]
    if not parts:
        return normalized_peer

    idx = max(0, len(parts) - trusted_proxies)
    resolved = _normalize_ip(parts[idx])
    return resolved or normalized_peer


def client_ip_from_request(request: HttpRequest) -> str:
    """Extract client IP from Django HttpRequest respecting TRUSTED_PROXY_COUNT."""
    peer = str(request.META.get("REMOTE_ADDR") or "")
    xff = str(request.META.get("HTTP_X_FORWARDED_FOR") or "")
    return _resolve_trusted_ip(peer, xff)


def client_ip_from_scope(scope: dict[str, Any]) -> str:
    """Extract client IP from ASGI scope respecting TRUSTED_PROXY_COUNT."""
    peer = ""
    client = scope.get("client")
    if isinstance(client, (list, tuple)) and client:
        peer = str(client[0] or "")
    headers = dict(scope.get("headers") or [])
    xff = headers.get(b"x-forwarded-for", b"").decode("latin1", errors="ignore")
    return _resolve_trusted_ip(peer, xff)


def check_fixed_window(
    bucket: str,
    *,
    limit: int,
    window_seconds: int,
    fail_closed: bool = False,
) -> RateLimitResult:
    """Check and increment a Redis fixed-window limit; returns RateLimitResult."""
    if limit <= 0:
        return RateLimitResult(allowed=False, remaining=0, retry_after=window_seconds, count=0)

    key = f"{RATE_PREFIX}{bucket}"
    client = None
    try:
        client = get_redis_client()
        raw = client.eval(_FIXED_WINDOW_LUA, 1, key, str(int(window_seconds)))
        count = int(raw[0])
        ttl = max(1, int(raw[1]))
        allowed = count <= limit
        remaining = max(0, limit - count)
        if not allowed:
            record_rate_limit(bucket.split(":", 1)[0])
        return RateLimitResult(
            allowed=allowed,
            remaining=remaining,
            retry_after=0 if allowed else ttl,
            count=count,
        )
    except (redis.RedisError, ValueError, TypeError):
        return RateLimitResult(
            allowed=not fail_closed,
            remaining=0 if fail_closed else limit,
            retry_after=window_seconds if fail_closed else 0,
            count=0,
        )
    finally:
        if client is not None:
            client.close()


def check_fixed_window_readonly(
    bucket: str,
    *,
    limit: int,
    window_seconds: int,
    fail_closed: bool = False,
) -> RateLimitResult:
    """Inspect a fixed-window counter without incrementing it."""
    if limit <= 0:
        return RateLimitResult(allowed=False, remaining=0, retry_after=window_seconds, count=0)

    key = f"{RATE_PREFIX}{bucket}"
    client = None
    try:
        client = get_redis_client()
        pipe = client.pipeline()
        pipe.get(key)
        pipe.ttl(key)
        raw_val, raw_ttl = pipe.execute()
        count = int(raw_val) if raw_val is not None else 0
        ttl = int(raw_ttl) if raw_ttl is not None and int(raw_ttl) > 0 else window_seconds
        allowed = count < limit
        return RateLimitResult(
            allowed=allowed,
            remaining=max(0, limit - count),
            retry_after=0 if allowed else ttl,
            count=count,
        )
    except (redis.RedisError, ValueError, TypeError):
        return RateLimitResult(
            allowed=not fail_closed,
            remaining=0 if fail_closed else limit,
            retry_after=window_seconds if fail_closed else 0,
            count=0,
        )
    finally:
        if client is not None:
            client.close()


def check_token_bucket(
    bucket: str,
    *,
    capacity: int,
    refill_per_sec: float,
    tokens: int = 1,
    ttl_seconds: int = 3600,
    fail_closed: bool = False,
) -> RateLimitResult:
    """Consume `tokens` from an atomic Redis token bucket."""
    if capacity <= 0:
        return RateLimitResult(allowed=False, remaining=0, retry_after=ttl_seconds)

    key = f"{RATE_PREFIX}tb:{bucket}"
    now_s = time.time()
    client = None
    try:
        client = get_redis_client()
        raw = client.eval(
            _BUCKET_LUA,
            1,
            key,
            str(int(capacity)),
            f"{float(refill_per_sec):.6f}",
            str(int(tokens)),
            f"{now_s:.6f}",
            str(int(ttl_seconds)),
        )
        allowed = int(raw[0]) == 1
        remaining = max(0, int(raw[1]))
        retry_after = max(0, int(raw[2]))
        return RateLimitResult(
            allowed=allowed,
            remaining=remaining,
            retry_after=0 if allowed else max(1, retry_after),
        )
    except (redis.RedisError, ValueError, TypeError):
        return RateLimitResult(
            allowed=not fail_closed,
            remaining=0 if fail_closed else capacity,
            retry_after=ttl_seconds if fail_closed else 0,
        )
    finally:
        if client is not None:
            client.close()


def get_active_ip_room_count(ip: str) -> int:
    """Return active (WAITING/ACTIVE) room count created by `ip`, pruning finished rooms."""
    from apps.game.models import GameSession

    key = f"{IP_ROOMS_PREFIX}{ip}"
    client = None
    try:
        client = get_redis_client()
        members = [str(m) for m in client.smembers(key)]
        if not members:
            return 0
        active_codes = set(
            GameSession.objects.filter(
                room_code__in=members,
                status__in=[GameSession.Status.WAITING, GameSession.Status.ACTIVE],
            ).values_list("room_code", flat=True)
        )
        stale = [code for code in members if code not in active_codes]
        if stale:
            client.srem(key, *stale)
        return len(active_codes)
    except redis.RedisError:
        return 0
    finally:
        if client is not None:
            client.close()


def track_ip_room(ip: str, room_code: str) -> None:
    """Record a newly created `room_code` under `ip` in Redis with a 24h TTL."""
    key = f"{IP_ROOMS_PREFIX}{ip}"
    client = None
    try:
        client = get_redis_client()
        pipe = client.pipeline()
        pipe.sadd(key, room_code)
        pipe.expire(key, 86400)
        pipe.execute()
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()


def acquire_ws_ip_slot(ip: str) -> tuple[bool, str]:
    """Enforce per-IP WS connection limits (rate + concurrent). Returns (allowed, conn_id)."""
    max_new_per_min = int(getattr(settings, "WS_NEW_PER_MIN_PER_IP", 10))
    max_concurrent = int(getattr(settings, "WS_MAX_CONCURRENT_PER_IP", 20))

    rate_res = check_fixed_window(
        f"ws_new:{ip}",
        limit=max_new_per_min,
        window_seconds=60,
        fail_closed=False,
    )
    if not rate_res.allowed:
        return False, ""

    conn_id = uuid.uuid4().hex
    now_s = time.time()
    exp_s = now_s + WS_CONN_ENTRY_TTL_SECONDS
    key = f"{WS_CONNS_PREFIX}{ip}"
    client = None
    try:
        client = get_redis_client()
        res = client.eval(
            _WS_ACQUIRE_LUA,
            1,
            key,
            f"{now_s:.3f}",
            f"{exp_s:.3f}",
            str(max_concurrent),
            conn_id,
            str(WS_CONN_ENTRY_TTL_SECONDS * 2),
        )
        allowed = int(res[0]) == 1
        if not allowed:
            record_rate_limit("ws_concurrent")
        return allowed, (conn_id if allowed else "")
    except (redis.RedisError, ValueError, TypeError):
        # Fail-open for Redis outage on WS slot tracking
        return True, conn_id
    finally:
        if client is not None:
            client.close()


def refresh_ws_ip_slot(ip: str, conn_id: str) -> None:
    """Refresh expiry timestamp for an active WS slot in Redis."""
    if not conn_id:
        return
    key = f"{WS_CONNS_PREFIX}{ip}"
    exp_s = time.time() + WS_CONN_ENTRY_TTL_SECONDS
    client = None
    try:
        client = get_redis_client()
        pipe = client.pipeline()
        pipe.zadd(key, {conn_id: exp_s}, xx=True)
        pipe.expire(key, WS_CONN_ENTRY_TTL_SECONDS * 2)
        pipe.execute()
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()


def release_ws_ip_slot(ip: str, conn_id: str) -> None:
    """Release an active WS slot for `ip` cleanly (idempotent)."""
    if not conn_id:
        return
    key = f"{WS_CONNS_PREFIX}{ip}"
    client = None
    try:
        client = get_redis_client()
        client.zrem(key, conn_id)
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()
