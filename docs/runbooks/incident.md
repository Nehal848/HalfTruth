# Incident Response Runbook

## Triage Checklist
1. Check `/health` (liveness) and `/ready` (DB + Redis connectivity).
2. Inspect structured JSON logs (`docker compose logs -f web supervisor`).
3. Verify no active migrations or DB locks (`python manage.py showmigrations`).
4. Check Redis latency/rate-limit spikes via `/metrics` and `/spectate/<code>/metrics.json`.
5. For suspected tampered or desynced rooms, export and verify replay:
   `python manage.py verify_replay <ROOM_CODE> --json`
   `python manage.py export_replay <ROOM_CODE>`
6. Clean stale abandoned rooms safely (dry-run first):
   `python manage.py cleanup_rooms --dry-run`
