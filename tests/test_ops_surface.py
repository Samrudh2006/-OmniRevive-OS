"""Operations-surface hygiene: readiness probe detail and metrics exposure."""

import os

from fastapi.testclient import TestClient

from backend.app.main import app


def _client() -> TestClient:
    return TestClient(app)


def test_readiness_probe_does_not_disclose_the_database_path():
    response = _client().get("/health/ready")
    body = response.json()
    persistence = body["data"]["checks"]["persistence"]
    assert isinstance(persistence, dict)
    assert "database_path" not in persistence
    assert "persistent_storage_configured" in persistence
    assert ".db" not in str(persistence)


def test_metrics_requires_the_configured_token(monkeypatch):
    client = _client()
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    assert client.get("/metrics").status_code == 200

    monkeypatch.setenv("METRICS_TOKEN", "s3cret")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"X-Metrics-Token": "nope"}).status_code == 401
    assert client.get("/metrics", headers={"X-Metrics-Token": "s3cret"}).status_code == 200
    assert client.get("/metrics", headers={"Authorization": "Bearer s3cret"}).status_code == 200
