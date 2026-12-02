# HalfTruth Operations Runbook

## 1. Health, Readiness & Metrics Endpoints

| Endpoint | Purpose | Auth / Notes |
|---|---|---|
| `GET /health` | Liveness + supervisor status (`ok` / `degraded` / `503`) | Open (`db`, `redis`, `supervisor` freshness `< 5s`) |
| `GET /ready` | Strict deployment readiness (`200 ready` / `503 not_ready`) | Checks PostgreSQL, zero pending migrations, and Redis `PING` |
| `GET /metrics` | Prometheus text exposition (multiprocess-aware) | Requires Django `is_staff` login OR matching `X-Metrics-Token` header; returns `404` otherwise |
| `POST /csp-report/` | Browser CSP violation ingestion | `@csrf_exempt`, rate-limited (`60/min/IP`), max 8 KB |

## 2. Common Failure Scenarios & Remediation

- **`/health` reports `supervisor: stale` or `missing`:**
  - Verify `supervisor` container is running (`docker compose ps supervisor`).
  - Run an immediate catch-up sweep manually: `python manage.py run_supervisor --once`.
- **`/ready` reports `migrations: pending`:**
  - Apply pending migrations before routing traffic: `python manage.py migrate --noinput`.
- **Judge link leaked or shared unintentionally:**
  - Host clicks **Regenerate judge link** (`POST /room/<code>/judge-link/rotate/`), immediately invalidating the old token and closing open spectator WS sockets with `4410`.
- **Rate-limit false positives behind reverse proxy:**
  - Set `TRUSTED_PROXY_COUNT` accurately (e.g., `1` behind single Nginx/ALB) and ensure proxy appends `X-Forwarded-For`. Leave `0` if exposed directly.

## 3. Room Purge (GDPR / Data Hygiene)
To permanently delete a room, its participants, append-only events, and Redis cached/presence keys:

```bash
python manage.py purge_room ABC123 --yes
```

For bulk aged-room cleanup respecting `FINISHED_SESSION_RETENTION_DAYS` (default 30 days):

```bash
python manage.py cleanup_rooms --dry-run
python manage.py cleanup_rooms
```

## 4. Backup & Disaster Recovery

Create a SHA-256 checksummed PostgreSQL custom-format backup:

```bash
DATABASE_URL=postgres://... bash scripts/backup.sh
```

Verify checksum integrity and restore into target database cleanly:

```bash
DATABASE_URL=postgres://... bash scripts/restore.sh backups/halftruth-YYYYMMDDTHHMMSSZ.dump
```
