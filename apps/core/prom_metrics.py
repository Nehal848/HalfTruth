"""Prometheus metrics collectors and multiprocess scrape helper (zero PII/high-cardinality labels)."""

import os
from typing import Any

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
)

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0)

ACTIONS_TOTAL = Counter(
    "halftruth_actions_total",
    "Total game actions processed through the pipeline.",
    ["mode", "action", "outcome"],
)

ACTION_LATENCY_SECONDS = Histogram(
    "halftruth_action_latency_seconds",
    "Latency of process_action execution in seconds.",
    ["mode", "action"],
    buckets=LATENCY_BUCKETS,
)

BROADCAST_LATENCY_SECONDS = Histogram(
    "halftruth_broadcast_latency_seconds",
    "Latency of broadcast_state fan-out in seconds.",
    ["mode"],
    buckets=LATENCY_BUCKETS,
)

WS_CONNECTIONS_ACTIVE = Gauge(
    "halftruth_ws_connections_active",
    "Currently open WebSocket connections by consumer kind.",
    ["kind"],
    multiprocess_mode="livesum",
)

WS_CLOSES_TOTAL = Counter(
    "halftruth_ws_closes_total",
    "Total WebSocket disconnections/closes by consumer kind and close code.",
    ["kind", "code"],
)

RATE_LIMITED_TOTAL = Counter(
    "halftruth_rate_limited_total",
    "Total rate-limit rejections by endpoint.",
    ["endpoint"],
)

SUPERVISOR_SWEEP_DURATION_SECONDS = Histogram(
    "halftruth_supervisor_sweep_duration_seconds",
    "Duration of supervisor sweeps in seconds.",
    ["sweep"],
    buckets=LATENCY_BUCKETS,
)

GAMES_ENDED_TOTAL = Counter(
    "halftruth_games_ended_total",
    "Total finished games by mode, result, and reason.",
    ["mode", "result", "reason"],
)


def record_action_metric(mode: str, action: str, outcome: str, duration_seconds: float) -> None:
    """Record pipeline action counter and latency histogram sample."""
    m = mode or "unknown"
    a = action or "unknown"
    o = outcome or "ok"
    ACTIONS_TOTAL.labels(mode=m, action=a, outcome=o).inc()
    ACTION_LATENCY_SECONDS.labels(mode=m, action=a).observe(max(0.0, float(duration_seconds)))


def record_broadcast_metric(mode: str, duration_seconds: float) -> None:
    """Record broadcast fan-out latency sample."""
    BROADCAST_LATENCY_SECONDS.labels(mode=mode or "unknown").observe(
        max(0.0, float(duration_seconds))
    )


def ws_connection_opened(kind: str) -> None:
    """Increment active WS connection gauge for `kind`."""
    WS_CONNECTIONS_ACTIVE.labels(kind=kind or "unknown").inc()


def ws_connection_closed(kind: str, code: int) -> None:
    """Decrement active WS connection gauge and increment close counter."""
    k = kind or "unknown"
    WS_CONNECTIONS_ACTIVE.labels(kind=k).dec()
    WS_CLOSES_TOTAL.labels(kind=k, code=str(int(code))).inc()


def record_rate_limit(endpoint: str) -> None:
    """Increment rate-limit rejection counter for `endpoint`."""
    RATE_LIMITED_TOTAL.labels(endpoint=endpoint or "unknown").inc()


def record_supervisor_sweep(sweep: str, duration_seconds: float) -> None:
    """Observe a supervisor sweep execution duration in seconds."""
    SUPERVISOR_SWEEP_DURATION_SECONDS.labels(sweep=sweep or "unknown").observe(
        max(0.0, float(duration_seconds))
    )


def record_game_ended(mode: str, result: str, reason: str) -> None:
    """Increment ended games counter."""
    GAMES_ENDED_TOTAL.labels(
        mode=mode or "unknown",
        result=result or "unknown",
        reason=reason or "unknown",
    ).inc()


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Serialize metrics cleanly (supporting PROMETHEUS_MULTIPROC_DIR when configured)."""
    mp_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR", "").strip()
    if mp_dir:
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        return generate_latest(registry), CONTENT_TYPE_LATEST
    return generate_latest(), CONTENT_TYPE_LATEST


def child_process_exit(pid: int | None = None) -> Any:
    """Mark a gunicorn/worker process dead cleanly when using PROMETHEUS_MULTIPROC_DIR."""
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR", "").strip():
        multiprocess.mark_process_dead(pid or os.getpid())
