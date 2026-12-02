"""Live measured server-side metrics and spectator TTL connection tracking."""

import contextlib
import math
import time
from typing import Any

import redis
from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.presence import SUPERVISOR_HEARTBEAT_KEY, get_redis_client

SPEC_KEY_PREFIX = "halftruth:spec:"
SPEC_TTL_SECONDS = 30
METRICS_KEY_PREFIX = "halftruth:metrics:"
METRICS_TTL_SECONDS = 3600


def spec_key(session_id: Any) -> str:
    return f"{SPEC_KEY_PREFIX}{session_id}"


def metric_key(session_id: Any, metric_name: str) -> str:
    return f"{METRICS_KEY_PREFIX}{session_id}:{metric_name}"


def increment_spectator(session_id: Any) -> int:
    """Increment active spectator counter for `session_id` with a 30s TTL."""
    client = None
    try:
        client = get_redis_client()
        key = spec_key(session_id)
        count = int(client.incr(key))
        client.expire(key, SPEC_TTL_SECONDS)
        return count
    except redis.RedisError:
        return 1
    finally:
        if client is not None:
            client.close()


def refresh_spectator(session_id: Any) -> None:
    """Refresh the 30s TTL on the room's spectator counter."""
    client = None
    try:
        client = get_redis_client()
        key = spec_key(session_id)
        if not client.expire(key, SPEC_TTL_SECONDS):
            client.set(key, "1", ex=SPEC_TTL_SECONDS)
    except redis.RedisError:
        pass
    finally:
        if client is not None:
            client.close()


def decrement_spectator(session_id: Any) -> int:
    """Decrement active spectator counter, deleting the key at <= 0."""
    client = None
    try:
        client = get_redis_client()
        key = spec_key(session_id)
        val = int(client.decr(key))
        if val <= 0:
            client.delete(key)
            return 0
        client.expire(key, SPEC_TTL_SECONDS)
        return val
    except redis.RedisError:
        return 0
    finally:
        if client is not None:
            client.close()


def get_spectator_count(session_id: Any) -> int:
    """Return active spectator count for `session_id` (0 if missing/expired)."""
    client = None
    try:
        client = get_redis_client()
        raw = client.get(spec_key(session_id))
        return max(0, int(raw)) if raw is not None else 0
    except (redis.RedisError, ValueError):
        return 0
    finally:
        if client is not None:
            client.close()


def compute_percentiles(samples: list[float]) -> dict[str, Any]:
    """Compute p50, p95, max, and count n from latency samples in milliseconds."""
    if not samples:
        return {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    ordered = sorted(float(x) for x in samples)
    n = len(ordered)
    p50_idx = min(n - 1, max(0, math.ceil(0.50 * n) - 1))
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    return {
        "p50": round(ordered[p50_idx], 2),
        "p95": round(ordered[p95_idx], 2),
        "max": round(ordered[-1], 2),
        "n": n,
    }


def record_latency(session_id: Any, metric_name: str, ms: float) -> None:
    """Push a measured millisecond duration into a capped Redis list (never raises)."""
    client = None
    try:
        window = int(getattr(settings, "METRICS_WINDOW_SIZE", 200))
        client = get_redis_client()
        key = metric_key(session_id, metric_name)
        pipe = client.pipeline()
        pipe.lpush(key, f"{max(0.0, ms):.3f}")
        pipe.ltrim(key, 0, max(0, window - 1))
        pipe.expire(key, METRICS_TTL_SECONDS)
        pipe.execute()
    except Exception:  # noqa: S110
        pass
    finally:
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()


def get_latency_stats(session_id: Any, metric_name: str) -> dict[str, Any]:
    """Read capped samples from Redis and compute p50/p95/max/n."""
    client = None
    try:
        client = get_redis_client()
        raw_items = client.lrange(metric_key(session_id, metric_name), 0, -1)
        samples = [float(x) for x in raw_items]
        return compute_percentiles(samples)
    except Exception:
        return {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    finally:
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()


def collect_metrics_snapshot(session: GameSession) -> dict[str, Any]:
    """Measure Redis/DB round trips, latency distributions, and connection counts."""
    now = timezone.now()
    server_t = int(now.timestamp() * 1000)

    redis_ms = 0.0
    supervisor_status = "missing"
    ack_stats = {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    pipeline_stats = {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    broadcast_stats = {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    spectators_count = 0

    client = None
    try:
        client = get_redis_client()
        t0 = time.perf_counter()
        client.ping()
        redis_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        raw_hb = client.get(SUPERVISOR_HEARTBEAT_KEY)
        if raw_hb is not None:
            try:
                age_s = (server_t - int(raw_hb)) / 1000.0
                supervisor_status = "ok" if age_s < 5.0 else "stale"
            except ValueError:
                supervisor_status = "stale"

        raw_spec = client.get(spec_key(session.id))
        if raw_spec is not None:
            spectators_count = max(0, int(raw_spec))

        window = int(getattr(settings, "METRICS_WINDOW_SIZE", 200))
        pipe = client.pipeline()
        pipe.lrange(metric_key(session.id, "ack_ms"), 0, max(0, window - 1))
        pipe.lrange(metric_key(session.id, "pipeline_ms"), 0, max(0, window - 1))
        pipe.lrange(metric_key(session.id, "broadcast_ms"), 0, max(0, window - 1))
        ack_raw, pipe_raw, bcast_raw = pipe.execute()

        ack_stats = compute_percentiles([float(x) for x in ack_raw])
        pipeline_stats = compute_percentiles([float(x) for x in pipe_raw])
        broadcast_stats = compute_percentiles([float(x) for x in bcast_raw])
    except Exception:  # noqa: S110
        pass
    finally:
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()

    db_ms = 0.0
    try:
        t0 = time.perf_counter()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    except Exception:  # noqa: S110
        pass

    actions_total = GameEventLog.objects.filter(session=session).exclude(role="").count()
    players_count = PlayerParticipant.objects.filter(session=session, connected=True).count()

    return {
        "type": "metrics",
        "server_t": server_t,
        "ack_ms": ack_stats,
        "pipeline_ms": pipeline_stats,
        "broadcast_ms": broadcast_stats,
        "redis_ms": redis_ms,
        "db_ms": db_ms,
        "actions_total": actions_total,
        "version": session.version,
        "connections": {
            "players": players_count,
            "spectators": spectators_count,
        },
        "supervisor": supervisor_status,
    }
