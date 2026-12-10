"""Telemetry endpoints must not answer with numbers nothing measured."""
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_unknown_rail_is_a_404_not_an_invented_sample():
    resp = client.get("/api/v1/research/ebpf-telemetry/zzz-not-a-rail")
    assert resp.status_code == 404
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "UNKNOWN_RAIL"
    assert "SBI" in body["error"]["known_rails"]


def test_known_rail_is_labelled_as_a_sample_not_a_kernel_reading():
    resp = client.get("/api/v1/research/ebpf-telemetry/SBI")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["ebpf_collector_attached"] is False
    assert data["status"] == "SAMPLE_ONLY_NOT_LIVE"


def test_context7_does_not_invent_an_invoice():
    data = client.get("/api/v1/telemetry/context7?bank_code=SBI").json()["data"]
    assert data["active_invoice_id"] is None
    assert data["dimensions"]["D3_enterprise_sla"]["invoice_value_inr"] is None


def test_context7_ledger_height_matches_the_ledger():
    data = client.get("/api/v1/telemetry/context7?bank_code=SBI").json()["data"]
    verified = client.get("/api/v1/audit/verify").json()["data"]
    assert data["dimensions"]["D6_merkle_hash_chain"]["ledger_chain_height"] == verified["total_events"]


def test_context7_reads_the_invoice_it_is_given():
    data = client.get("/api/v1/telemetry/context7?bank_code=SBI&invoice_id=inv_enterprise_998").json()["data"]
    assert data["active_invoice_id"] == "inv_enterprise_998"
    assert data["dimensions"]["D3_enterprise_sla"]["invoice_value_inr"] == 85000.0


def test_surge_stream_does_not_publish_a_throughput_claim():
    data = client.get("/api/v1/streaming/surge-stream?rate_tps=200&duration_sec=0.1").json()["data"]
    assert data["is_simulated"] is True
    assert "actual_throughput_tps" not in data
    assert data["events_generated"] == 20
    assert "not app, payment-network or clearing throughput" in data["measurement_note"]


def test_columnar_olap_defaults_to_the_real_invoice_table():
    data = client.get("/api/v1/streaming/columnar-olap").json()["data"]
    assert data["is_simulated"] is False
    assert data["source"] == "invoice records in this deployment's database"
    assert data["matched_records"] <= data["rows_scanned"]
    assert data["mean_latency_ms"] is None


def test_columnar_olap_sample_says_it_is_synthetic():
    data = client.get("/api/v1/streaming/columnar-olap?sample=true").json()["data"]
    assert data["is_simulated"] is True
    assert "synthetic" in data["source"]
    assert data["rows_scanned"] == 2500


def test_server_reach_says_it_does_not_probe():
    data = client.get("/api/v1/system/server-reach").json()["data"]
    assert data["is_simulated"] is True
    assert data["external_probes"] is False
    assert data["cluster_status"] == "SIMULATED_NOT_PROBED"
    assert "no node or switch is probed" in data["measurement_note"]
    # A fabricated time.time() moved on every call; a real one does not.
    first = data["load_balancer"]["last_rebalance_timestamp"]
    second = client.get("/api/v1/system/server-reach").json()["data"]["load_balancer"]["last_rebalance_timestamp"]
    assert first == second
