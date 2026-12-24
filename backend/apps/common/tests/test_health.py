from unittest.mock import patch

import pytest

from apps.common.tasks import heartbeat


def test_live(client):
    assert client.get("/api/v1/health/").json() == {"status": "ok"}


@pytest.mark.django_db
def test_ready(client):
    response = client.get("/api/v1/health/ready/")
    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "redis": "ok"}


@pytest.mark.django_db
def test_ready_reports_redis_failure(client):
    with patch("apps.common.views._redis", side_effect=ConnectionError):
        response = client.get("/api/v1/health/ready/")
    assert response.status_code == 503
    assert response.json()["checks"]["redis"] == "error"


def test_schema_requires_admin(client):
    assert client.get("/api/v1/schema/").status_code == 403


def test_heartbeat():
    assert heartbeat() == "ok"
