# Observability Runbook

## Built-in Endpoints & Telemetry
- `/health`, `/ready`, `/version`, `/metrics` (Prometheus text format via `prometheus-client`)
- `LOG_FORMAT=json` emits structured logs with `request_id`, HTTP duration, and sanitized events (`apps/core/logging.py`).

## Compose Observability Profile
Start the stack with Prometheus (`http://localhost:9090` or worktree-mapped port) enabled:
```bash
docker compose --profile observability up -d
```

## Useful PromQL / Log Queries
- **HTTP request rate & error rate:** `rate(halftruth_http_requests_total[5m])`
- **Action pipeline latency:** `histogram_quantile(0.95, rate(halftruth_action_duration_ms_bucket[5m]))`
- **WebSocket active connections:** `halftruth_ws_active_connections`
- **Supervisor sweep / errors:** `docker compose logs supervisor | grep -E "overheat|timeout|ERROR"`
- **Per-room Redis latency window:** `GET /spectate/<ROOM_CODE>/metrics.json`
