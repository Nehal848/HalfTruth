"""Core HTTP views."""

import redis
from django.conf import settings
from django.db import connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render


def home(request: HttpRequest) -> HttpResponse:
    """Render the Phase 0 home page with the WebSocket echo tester."""
    return render(request, "core/home.html")


def health(request: HttpRequest) -> JsonResponse:
    """Check PostgreSQL and Redis connectivity."""
    db_status = "ok"
    redis_status = "ok"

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
        )
        if not client.ping():
            redis_status = "error"
    except Exception:
        redis_status = "error"
    finally:
        if client is not None:
            client.close()

    all_ok = db_status == "ok" and redis_status == "ok"
    return JsonResponse(
        {
            "status": "ok" if all_ok else "error",
            "db": db_status,
            "redis": redis_status,
        },
        status=200 if all_ok else 503,
    )
