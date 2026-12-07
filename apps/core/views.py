"""Core HTTP views including health checks and CSP violation intake."""

import json
import logging
import secrets

import redis
from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.core.logging import redact_tokens
from apps.core.prom_metrics import render_prometheus_metrics
from apps.core.ratelimit import check_fixed_window, client_ip_from_request
from apps.game.presence import SUPERVISOR_HEARTBEAT_KEY

csp_logger = logging.getLogger("apps.core.csp")
CSP_REPORT_MAX_BYTES = 8192


def home(request: HttpRequest) -> HttpResponse:
    """Render the Phase 0 home page with the WebSocket echo tester."""
    return render(request, "core/home.html")


def health(request: HttpRequest) -> JsonResponse:
    """Check PostgreSQL, Redis, and supervisor heartbeat freshness."""
    db_status = "ok"
    redis_status = "ok"
    supervisor_status = "missing"

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        db_status = "error"

    client = None
    try:
        client = redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )
        if not client.ping():
            redis_status = "error"
        else:
            raw_hb = client.get(SUPERVISOR_HEARTBEAT_KEY)
            if raw_hb is not None:
                try:
                    hb_ms = int(raw_hb)
                    age_s = (timezone.now().timestamp() * 1000 - hb_ms) / 1000.0
                    supervisor_status = "ok" if age_s < 5.0 else "stale"
                except ValueError:
                    supervisor_status = "stale"
    except Exception:
        redis_status = "error"
    finally:
        if client is not None:
            client.close()

    if db_status != "ok" or redis_status != "ok":
        return JsonResponse(
            {
                "status": "error",
                "db": db_status,
                "redis": redis_status,
                "supervisor": supervisor_status,
            },
            status=503,
        )

    overall = "ok" if supervisor_status == "ok" else "degraded"
    return JsonResponse(
        {
            "status": overall,
            "db": db_status,
            "redis": redis_status,
            "supervisor": supervisor_status,
        },
        status=200,
    )


def ready(request: HttpRequest) -> JsonResponse:
    """Readiness probe: PostgreSQL, zero unapplied migrations, and Redis."""
    db_ok = False
    migrations_ok = False
    redis_ok = False

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_ok = True
    except Exception:
        db_ok = False

    if db_ok:
        try:
            executor = MigrationExecutor(connection)
            plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
            migrations_ok = len(plan) == 0
        except Exception:
            migrations_ok = False

    client = None
    try:
        client = redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )
        redis_ok = bool(client.ping())
    except Exception:
        redis_ok = False
    finally:
        if client is not None:
            client.close()

    is_ready = db_ok and migrations_ok and redis_ok
    return JsonResponse(
        {
            "status": "ready" if is_ready else "not_ready",
            "db": "ok" if db_ok else "error",
            "migrations": "ok" if migrations_ok else "pending",
            "redis": "ok" if redis_ok else "error",
        },
        status=200 if is_ready else 503,
    )


@csrf_exempt
@require_POST
def csp_report(request: HttpRequest) -> HttpResponse:
    """Accept browser CSP violation reports safely (rate-limited, <=8 KB, redacted)."""
    ip = client_ip_from_request(request)
    limit = int(getattr(settings, "CSP_REPORT_LIMIT_PER_MIN", 60))
    rl = check_fixed_window(
        f"csp:{ip}",
        limit=limit,
        window_seconds=60,
        fail_closed=False,
    )
    if not rl.allowed:
        resp = HttpResponse("Too many reports.", status=429)
        resp["Retry-After"] = str(max(1, rl.retry_after))
        return resp

    raw_body = request.body or b""
    if len(raw_body) > CSP_REPORT_MAX_BYTES:
        return HttpResponse("Payload too large.", status=413)

    if not raw_body:
        return HttpResponse(status=204)

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return HttpResponse("Invalid JSON.", status=400)

    if not isinstance(parsed, dict):
        return HttpResponse("Invalid report shape.", status=400)

    report = parsed.get("csp-report")
    body = report if isinstance(report, dict) else parsed
    violated = redact_tokens(str(body.get("violated-directive") or "")[:120])
    blocked = redact_tokens(str(body.get("blocked-uri") or "")[:200]).split("?", 1)[0]
    doc_uri = redact_tokens(str(body.get("document-uri") or "")[:200]).split("?", 1)[0]
    csp_logger.warning(
        "csp_violation directive=%s blocked_uri=%s document_uri=%s",
        violated,
        blocked,
        doc_uri,
    )
    return HttpResponse(status=204)


@require_GET
def metrics_view(request: HttpRequest) -> HttpResponse:
    """Expose Prometheus metrics only to staff users or valid X-Metrics-Token callers."""
    is_staff = bool(getattr(request.user, "is_authenticated", False) and request.user.is_staff)
    expected_token = str(getattr(settings, "METRICS_AUTH_TOKEN", "") or "")
    provided_token = str(request.META.get("HTTP_X_METRICS_TOKEN") or "")
    token_ok = bool(
        expected_token and provided_token and secrets.compare_digest(provided_token, expected_token)
    )
    if not (is_staff or token_ok):
        raise Http404("Not found.")

    payload, content_type = render_prometheus_metrics()
    resp = HttpResponse(payload, content_type=content_type)
    resp["Cache-Control"] = "no-store"
    return resp


@require_GET
def version_view(request: HttpRequest) -> JsonResponse:
    """Return application and engine version metadata."""
    return JsonResponse(
        {
            "app": "halftruth",
            "engine_version": str(getattr(settings, "ENGINE_VERSION", "1")),
            "demo_mode": bool(getattr(settings, "DEMO_MODE", False)),
            "question_generator_backend": str(
                getattr(settings, "QUESTION_GENERATOR_BACKEND", "none")
            ),
        }
    )
