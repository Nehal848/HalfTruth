# Deployment & Startup Runbook

## Local Stack (Docker Compose)
```bash
docker compose up --build -d
docker compose ps
```
Starts PostgreSQL (`db`), Redis (`redis`), Daphne ASGI (`web` on port `8000`), and `run_supervisor` (`supervisor`). Migrations run automatically before `daphne` starts.

## Production Checks
- Image builds multi-stage `Dockerfile` target `runtime` (`USER app`, `--require-hashes -r requirements.lock`, compiled Tailwind `app.css`, `collectstatic --noinput`).
- Validate settings before release:
  `DJANGO_SETTINGS_MODULE=config.settings.prod python manage.py check --deploy --fail-level WARNING`
- Render startup wrapper: [scripts/start_render.sh](../../scripts/start_render.sh).
