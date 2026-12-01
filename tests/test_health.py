"""Tests for the /health endpoint."""

import pytest
from django.test import Client


@pytest.mark.django_db
def test_health_endpoint_returns_ok(client: Client) -> None:
    """Health endpoint returns 200 with db and redis status ok."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "redis": "ok",
    }
