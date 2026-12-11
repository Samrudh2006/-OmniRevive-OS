"""Operations-surface hygiene: probe endpoints disclose a verdict, not deployment internals."""

from fastapi.testclient import TestClient

from backend.app.main import app

INTERNAL_KEYS = (
    "backend",
    "persistent_storage_configured",
    "redis_configured",
    "ephemeral_disk_risk",
    "journal_mode",
    "events",
    "head_sequence",
    "database_path",
    "latency_ms",
)


def _client() -> TestClient:
    return TestClient(app)


def test_readiness_probe_discloses_no_deployment_internals(monkeypatch):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    body = _client().get("/health/ready").json()
    checks = body["data"]["checks"]
    assert set(checks) == {"database", "audit_chain", "redis", "persistence"}
    for name, detail in checks.items():
        assert list(detail) == ["status"], f"{name} leaked {sorted(detail)}"
        assert isinstance(detail["status"], str)
    serialized = str(body)
    for key in INTERNAL_KEYS:
        assert key not in serialized, f"readiness body leaked {key}"
    assert ".db" not in serialized


def test_readiness_probe_shows_internals_to_the_operations_token(monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "s3cret")
    client = _client()
    refused = client.get("/health/ready", headers={"X-Metrics-Token": "nope"}).json()["data"]["checks"]["persistence"]
    assert list(refused) == ["status"]
    detail = client.get("/health/ready", headers={"X-Metrics-Token": "s3cret"}).json()["data"]["checks"]["persistence"]
    assert "persistent_storage_configured" in detail
    assert "database_path" not in detail


def test_health_endpoint_hides_demo_posture_from_anonymous_callers(monkeypatch):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    public = _client().get("/health").json()["data"]
    assert public["status"] == "healthy"
    assert "safe_demo_mode" not in public
    assert "environment" not in public

    monkeypatch.setenv("METRICS_TOKEN", "s3cret")
    privileged = _client().get("/health", headers={"X-Metrics-Token": "s3cret"}).json()["data"]
    assert "safe_demo_mode" in privileged
    assert "environment" in privileged


def test_metrics_requires_the_configured_token(monkeypatch):
    client = _client()
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    assert client.get("/metrics").status_code == 200

    monkeypatch.setenv("METRICS_TOKEN", "s3cret")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"X-Metrics-Token": "nope"}).status_code == 401
    assert client.get("/metrics", headers={"X-Metrics-Token": "s3cret"}).status_code == 200
    assert client.get("/metrics", headers={"Authorization": "Bearer s3cret"}).status_code == 200
