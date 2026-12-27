import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)

def test_contract_healthcheck():
    response = client.get("/health")
    assert response.status_code == 200
    json_data = response.json()
    assert json_data["success"] is True
    assert "data" in json_data
    assert "trace_id" in json_data

def test_contract_simulated_failure_valid():
    payload = {
        "payment_id": "pay_test_contract_01",
        "amount": 2499.0,
        "error_code": "GATEWAY_ERROR",
        "error_description": "Bank timeout",
        "customer_phone": "+919876543210",
        "customer_email": "user@example.com"
    }
    response = client.post("/api/v1/simulate/failure", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["payment_id"] == "pay_test_contract_01"
    assert "decision_trace" in data["data"]
    assert "trace_id" in data

def test_contract_b2b_voice_turn_valid():
    payload = {
        "call_session_id": "call_123",
        "invoice_id": "inv_998",
        "customer_speech_text": "Sir invoice mein hamara GST number galat hai, correct GSTIN 29AABCU9603R1Z2 daal kar bhejiye.",
        "invoice_amount": 85000.0
    }
    response = client.post("/api/v1/b2b/voice/turn", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["action_taken"] == "MUTATE_RAZORPAY_INVOICE"
    assert "trace_id" in data

def test_contract_audit_verify_endpoint():
    response = client.get("/api/v1/audit/verify")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "valid" in data["data"]
    assert data["data"]["tampering_detected"] is False

def test_contract_http_422_validation_error():
    # Negative amount violates schema gt=0.0
    payload = {
        "payment_id": "pay_invalid",
        "amount": -100.0
    }
    response = client.post("/api/v1/simulate/failure", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "SCHEMA_VALIDATION_ERROR"
    assert "trace_id" in data

def test_contract_security_headers_present():
    response = client.get("/health")
    headers = response.headers
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "DENY"
    assert headers.get("X-Trace-ID") is not None

def test_contract_prometheus_metrics():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "omnirevive_recovery_requests_total" in response.text
    assert "omnirevive_diagnostic_latency_seconds" in response.text

def test_contract_roi_calculator():
    response = client.get("/api/v1/analytics/roi?monthly_gmv=10000000&failure_rate_pct=15.0")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["monthly_gmv_inr"] == 10000000.0
    assert data["data"]["failed_gmv_inr"] == 1500000.0
    # No benchmark has run in this test deployment, so no recovery rate is projected.
    assert data["data"]["projected_monthly_recovered_gmv_inr"] is None
    assert data["data"]["benchmark_recovery_rate_pct"] is None
    assert data["data"]["recovery_rate_source"].startswith("unavailable")
    assert "retained_customers_monthly" in data["data"]

def test_roi_uses_measured_benchmark_rate(monkeypatch):
    """A benchmark run's measured rate drives the projection; nothing is hardcoded."""
    from backend.app.services import telemetry_service as ts

    monkeypatch.setitem(ts.LATEST_BENCHMARK_CACHE, "run_count", 1)
    monkeypatch.setitem(ts.LATEST_BENCHMARK_CACHE, "gmv_recovery_rate_pct", 33.0)
    monkeypatch.setitem(ts.LATEST_BENCHMARK_CACHE, "measured_at", 1765000000.0)

    data = client.get("/api/v1/analytics/roi?monthly_gmv=10000000&failure_rate_pct=15.0").json()["data"]
    assert data["benchmark_recovery_rate_pct"] == 33.0
    assert data["recovery_rate_source"].startswith("measured")
    # 15% of 10,000,000 failed, 33% of that recovered
    assert data["projected_monthly_recovered_gmv_inr"] == 495000.0
    assert data["projected_annual_recovered_gmv_inr"] == 5940000.0


def test_copilot_benchmark_answer_reflects_no_run():
    from backend.app.services import telemetry_service as ts
    assert int(ts.LATEST_BENCHMARK_CACHE.get("run_count") or 0) == 0
    body = client.post("/api/v1/copilot/chat", json={"query": "what is your benchmark recovery rate?"}).json()
    text = str(body)
    assert "42.24" not in text and "77.0%" not in text
    assert "No benchmark has been run" in text


def test_contract_upi_qr_generation():
    payload = {
        "payment_id": "pay_test_upi_88",
        "amount": 3499.0,
        "merchant_vpa": "razorpay.test@icici",
        "merchant_name": "Test Merchant"
    }
    response = client.post("/api/v1/recovery/upi-qr", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "upi://" in data["data"]["upi_uri"]
    assert "gpay" in data["data"]["app_intents"]
    # The endpoint used to return an SVG that drew finder squares and a logo
    # with fixed rectangles: nothing could scan it. It now returns the intent
    # links a phone can open, and no picture that pretends to be a QR code.
    assert "svg_qr" not in data["data"]

def test_contract_server_reachability():
    response = client.get("/api/v1/system/server-reach")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "nodes" in data["data"]
    assert len(data["data"]["nodes"]) == 7
    assert "ap-south-1" in data["data"]["active_region"]
    assert "load_balancer" in data["data"]
    assert "HDFC" in data["data"]["load_balancer"]["active_distribution"]

def test_contract_rebalance_traffic():
    # Test optimal rebalancing
    response = client.post("/api/v1/system/rebalance-traffic", json={"action": "OPTIMIZE"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "updated_distribution" in data
    assert data["updated_distribution"]["HDFC"] >= 40

    # Test SBI 504 failover
    response_failover = client.post("/api/v1/system/rebalance-traffic", json={"action": "FAILOVER_SBI"})
    assert response_failover.status_code == 200
    data_failover = response_failover.json()
    assert data_failover["success"] is True
    assert data_failover["updated_distribution"]["SBI"] == 0

def test_contract_seo_robots_txt():
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    text = response.text
    assert "User-agent:" in text
    assert "Googlebot" in text
    assert "GPTBot" in text
    assert "ClaudeBot" in text
    assert "Sitemap:" in text

def test_contract_seo_sitemap_xml():
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    assert "xml" in response.headers["content-type"]
    text = response.text
    assert "<urlset" in text
    assert "https://omnirevive-os.onrender.com/ai-revenue-recovery" in text
    assert "https://omnirevive-os.onrender.com/payment-failure-recovery" in text
    assert "https://omnirevive-os.onrender.com/architecture" in text

def test_contract_seo_dedicated_pages():
    routes = [
        "/ai-revenue-recovery",
        "/payment-failure-recovery",
        "/b2b-dispute-resolution",
        "/architecture",
        "/idempotency-protection",
        "/audit-ledger",
        "/benchmarks",
        "/faq",
        "/documentation",
        "/about"
    ]
    for route in routes:
        resp = client.get(route)
        assert resp.status_code == 200, f"Route {route} failed with {resp.status_code}"
        assert "text/html" in resp.headers["content-type"]
        assert "OmniRevive-OS" in resp.text
        assert "schema.org" in resp.text.lower()
