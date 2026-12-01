"""Strict-profile API surface and EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES gating tests."""

from fastapi.testclient import TestClient

from backend.app.config import Settings, settings
from backend.app.main import (
    EXPERIMENTAL_SHOWCASE_PREFIXES,
    _path_matches_prefixes,
    app,
    create_app,
)

CORE_EXPECTED_PATHS = (
    "/health",
    "/health/live",
    "/health/ready",
    "/metrics",
    "/api/v1/dashboard/summary",
    "/api/v1/audit/verify",
    "/api/v1/audit/events",
    "/aws/cedar/policies",
    "/api/v1/webhooks/razorpay",
    "/api/v1/simulate/failure",
    "/api/v1/b2b/voice/turn",
    "/api/v1/cfo/approve",
    "/api/v1/telemetry/npci-switch",
    "/api/v1/telemetry/context7",
)

REPRESENTATIVE_EXPERIMENTAL_GET_PATHS = (
    "/api/v1/research/ebpf-telemetry/SBI",
    "/api/v1/streaming/surge-stream?rate_tps=100&duration_sec=0.05",
    "/api/v1/streaming/columnar-olap?bank=HDFC",
    "/api/v1/streaming/wasm-codec.wasm",
    "/api/v1/streaming/codec-config",
    "/api/v1/edge/cache-asset?asset_uri=/test.js&pop_id=mum-edge-01",
    "/api/v1/eval/metrics",
    "/api/v1/eval/traces",
    "/api/v1/telemetry/forex-rates",
    "/api/v1/telemetry/bank-pings",
    "/agency/status",
    "/agency/divisions",
)

REPRESENTATIVE_EXPERIMENTAL_POST_PATHS = (
    ("/api/v1/research/gnn-cascade", {"initial_failed_bank": "SBI", "failure_severity": 0.85}),
    ("/api/v1/research/federated-round", None),
    ("/api/v1/research/pinn-queue", {"bank_issuer": "HDFC", "current_queue_depth": 500}),
    ("/api/v1/research/cbdc-mint", {"payment_id": "pay_strict_check", "amount_inr": 1000.0}),
    ("/api/v1/research/zk-dispute-proof", {"transaction_id": "tx_strict_1", "amount_inr": 5000.0}),
    ("/api/v1/edge/resolve-pop", {"latitude": 17.44, "longitude": 78.34}),
    ("/api/v1/eval/run-suite", {"sample_size": 4, "domain": "ALL_RAILS"}),
    ("/agency/c-suite/debate", None),
    ("/agency/swarm/stress-test?total_transactions=100&outage_severity=0.9", None),
)


def test_experimental_routes_toggle_defaults_and_matrix(monkeypatch):
    assert Settings.model_fields["SAFE_DEMO_MODE"].default is True
    assert Settings.model_fields["EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES"].default is None

    # Default SAFE_DEMO_MODE=True -> effectively enabled
    assert Settings(SAFE_DEMO_MODE=True).experimental_research_routes_enabled is True
    assert Settings(SAFE_DEMO_MODE=True, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=True).experimental_research_routes_enabled is True
    assert Settings(SAFE_DEMO_MODE=True, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=False).experimental_research_routes_enabled is False

    # Strict SAFE_DEMO_MODE=False -> disabled unless explicitly set true
    assert Settings(SAFE_DEMO_MODE=False).experimental_research_routes_enabled is False
    assert Settings(SAFE_DEMO_MODE=False, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=False).experimental_research_routes_enabled is False
    assert Settings(SAFE_DEMO_MODE=False, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=True).experimental_research_routes_enabled is True

    # Environment variable parsing preserves behavior
    monkeypatch.setenv("SAFE_DEMO_MODE", "false")
    monkeypatch.delenv("EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES", raising=False)
    env_strict = Settings()
    assert env_strict.SAFE_DEMO_MODE is False
    assert env_strict.EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES is None
    assert env_strict.experimental_research_routes_enabled is False

    monkeypatch.setenv("EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES", "true")
    env_override = Settings()
    assert env_override.experimental_research_routes_enabled is True


def test_validate_production_readiness_compatibility(monkeypatch):
    assert Settings(SAFE_DEMO_MODE=True).validate_production_readiness() == []

    monkeypatch.delenv("API_AUTH_KEY", raising=False)
    monkeypatch.delenv("CFO_AUTH_KEY", raising=False)
    monkeypatch.delenv("RAZORPAY_WEBHOOK_SECRET", raising=False)
    issues_default = Settings(SAFE_DEMO_MODE=False).validate_production_readiness()
    issues_override = Settings(SAFE_DEMO_MODE=False, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=True).validate_production_readiness()
    assert len(issues_default) == 3
    assert issues_override == issues_default

    monkeypatch.setenv("API_AUTH_KEY", "prod_api_key_at_least_16_chars")
    monkeypatch.setenv("CFO_AUTH_KEY", "prod_cfo_key_at_least_16_chars")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "prod_webhook_secret_value_1234")
    assert Settings(SAFE_DEMO_MODE=False).validate_production_readiness() == []


def test_strict_profile_unmounts_experimental_and_streaming_showcase_routes(monkeypatch):
    strict_settings = Settings(SAFE_DEMO_MODE=False)
    strict_app = create_app(strict_settings)
    strict_client = TestClient(strict_app)

    spec = strict_app.openapi()
    paths = set(spec["paths"].keys())
    tag_names = {t["name"] for t in spec.get("tags", [])}

    assert "AI Evaluation & Observability" not in tag_names
    assert not any(_path_matches_prefixes(p, EXPERIMENTAL_SHOWCASE_PREFIXES) for p in paths)

    for core_path in CORE_EXPECTED_PATHS:
        assert core_path in paths, f"Core path unexpectedly missing in strict profile: {core_path}"

    for get_path in REPRESENTATIVE_EXPERIMENTAL_GET_PATHS:
        resp = strict_client.get(get_path)
        assert resp.status_code == 404, f"Expected 404 for {get_path}, got {resp.status_code}"
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("X-Trace-ID")

    for post_path, payload in REPRESENTATIVE_EXPERIMENTAL_POST_PATHS:
        resp = strict_client.post(post_path, json=payload) if payload is not None else strict_client.post(post_path)
        assert resp.status_code == 404, f"Expected 404 for {post_path}, got {resp.status_code}"

    # Browser-style Accept header on /agency/* still returns structured JSON 404
    agency_html_resp = strict_client.get("/agency/status", headers={"Accept": "text/html"})
    assert agency_html_resp.status_code == 404
    assert agency_html_resp.json()["success"] is False

    # Core telemetry and SRE probes remain live; strict core mutations stay mounted & auth-gated (401, not 404)
    monkeypatch.setattr(settings, "SAFE_DEMO_MODE", False)
    assert strict_client.get("/health").status_code == 200
    assert strict_client.get("/api/v1/telemetry/npci-switch").status_code == 200
    assert strict_client.get("/aws/cedar/policies").status_code == 200
    assert strict_client.post("/api/v1/simulate/failure", json={"payment_id": "pay_s1", "amount": 500.0}).status_code == 401
    auth_sim = strict_client.post(
        "/api/v1/simulate/failure",
        json={"payment_id": "pay_s2", "amount": 500.0},
        headers={"X-API-Key": settings.API_AUTH_KEY},
    )
    assert auth_sim.status_code == 200


def test_strict_profile_explicit_override_exposes_experimental_routes(monkeypatch):
    override_settings = Settings(SAFE_DEMO_MODE=False, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=True)
    override_app = create_app(override_settings)
    override_client = TestClient(override_app)

    paths = set(override_app.openapi()["paths"].keys())
    assert "/api/v1/research/gnn-cascade" in paths
    assert "/api/v1/streaming/surge-stream" in paths
    assert "/api/v1/telemetry/live-stream" in paths
    assert "/api/v1/eval/metrics" in paths
    assert "/agency/status" in paths
    assert "/api/v1/edge/resolve-pop" in paths

    assert override_client.post("/api/v1/research/gnn-cascade", json={"initial_failed_bank": "SBI", "failure_severity": 0.8}).status_code == 200
    assert override_client.get("/api/v1/streaming/surge-stream?rate_tps=100&duration_sec=0.05").status_code == 200
    assert override_client.get("/api/v1/eval/metrics").status_code == 200
    assert override_client.get("/agency/status").status_code == 200
    # Strict auth on core mutations still remains enforced even with experimental override
    monkeypatch.setattr(settings, "SAFE_DEMO_MODE", False)
    assert override_client.post("/api/v1/simulate/failure", json={"payment_id": "pay_ov1", "amount": 500.0}).status_code == 401


def test_demo_mode_explicit_disable_hides_experimental_routes():
    demo_restricted_app = create_app(Settings(SAFE_DEMO_MODE=True, EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES=False))
    demo_restricted_client = TestClient(demo_restricted_app)

    paths = set(demo_restricted_app.openapi()["paths"].keys())
    assert not any(_path_matches_prefixes(p, EXPERIMENTAL_SHOWCASE_PREFIXES) for p in paths)
    assert demo_restricted_client.post("/api/v1/research/gnn-cascade", json={}).status_code == 404
    assert demo_restricted_client.get("/api/v1/telemetry/live-stream").status_code == 404
    assert demo_restricted_client.get("/agency/status").status_code == 404
    assert demo_restricted_client.get("/health").status_code == 200


def test_default_app_and_runtime_toggle_compatibility(monkeypatch):
    default_client = TestClient(app)
    assert settings.SAFE_DEMO_MODE is True
    assert settings.experimental_research_routes_enabled is True
    assert default_client.post("/api/v1/research/gnn-cascade", json={"initial_failed_bank": "SBI"}).status_code == 200
    assert default_client.get("/api/v1/eval/metrics").status_code == 200

    # Runtime monkeypatch on default settings also gates experimental paths cleanly
    monkeypatch.setattr(settings, "EXPOSE_EXPERIMENTAL_RESEARCH_ROUTES", False)
    r_research = default_client.post("/api/v1/research/gnn-cascade", json={"initial_failed_bank": "SBI"})
    assert r_research.status_code == 404
    assert r_research.json()["error"]["code"] == "HTTP_404"
    assert r_research.headers.get("X-Trace-ID")
    assert default_client.get("/api/v1/telemetry/live-stream").status_code == 404
    # Core telemetry remains accessible
    assert default_client.get("/api/v1/telemetry/npci-switch").status_code == 200
