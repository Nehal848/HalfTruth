"""Tests for the /health endpoint including supervisor heartbeat checks."""

from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.game.management.commands.run_supervisor import write_heartbeat
from apps.game.presence import SUPERVISOR_HEARTBEAT_KEY, get_redis_client


@pytest.mark.django_db
def test_health_endpoint_supervisor_states(client: Client) -> None:
    """Health reports ok when supervisor fresh, degraded when missing/stale."""
    r = get_redis_client()
    try:
        r.delete(SUPERVISOR_HEARTBEAT_KEY)
        resp_missing = client.get("/health")
        assert resp_missing.status_code == 200
        assert resp_missing.json() == {
            "status": "degraded",
            "db": "ok",
            "redis": "ok",
            "supervisor": "missing",
        }

        stale_ms = int((timezone.now() - timedelta(seconds=10)).timestamp() * 1000)
        r.set(SUPERVISOR_HEARTBEAT_KEY, str(stale_ms), ex=30)
        resp_stale = client.get("/health")
        assert resp_stale.status_code == 200
        assert resp_stale.json() == {
            "status": "degraded",
            "db": "ok",
            "redis": "ok",
            "supervisor": "stale",
        }

        write_heartbeat()
        resp_ok = client.get("/health")
        assert resp_ok.status_code == 200
        assert resp_ok.json() == {
            "status": "ok",
            "db": "ok",
            "redis": "ok",
            "supervisor": "ok",
        }
    finally:
        r.delete(SUPERVISOR_HEARTBEAT_KEY)
        r.close()


@pytest.mark.django_db
def test_health_endpoint_returns_503_when_redis_unavailable(client: Client, settings) -> None:
    """Health endpoint returns 503 with redis=error when Redis cannot be reached."""
    settings.REDIS_URL = "redis://127.0.0.1:6399/0"
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "error"
    assert response.json()["db"] == "ok"
    assert response.json()["redis"] == "error"
