"""Telemetry endpoints must not answer with numbers nothing measured."""
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def _operator():
    from backend.app.config import settings

    return {"X-API-Key": settings.API_AUTH_KEY}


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
    assert data["cluster_status"] == "NOT_PROBED"
    assert data["global_p99_latency_ms"] is None
    for node in data["nodes"]:
        assert node["latency_ms"] is None
        assert node["packet_loss_pct"] is None
        assert node["sla_uptime"] is None
        assert node["status"] == "NOT_PROBED"
    assert "nothing is probed" in data["measurement_note"]
    # A fabricated time.time() moved on every call; a real one does not.
    first = data["load_balancer"]["last_rebalance_timestamp"]
    second = client.get("/api/v1/system/server-reach").json()["data"]["load_balancer"]["last_rebalance_timestamp"]
    assert first == second


def test_bank_pulse_starts_unmeasured_and_says_so():
    data = client.get("/api/v1/gateways/bank-pulse").json()["data"]
    assert data, "expected the rail list"
    for row in data:
        if row["measurement_source"] is None:
            assert row["latency_p95_ms"] is None, row
            assert row["error_rate"] is None, row
            assert row["health_status"] == "NOT_PROBED", row
            assert row["last_probed_at"] is None, row


def test_bank_pulse_synthetic_scan_is_labelled():
    rows = client.post("/api/v1/gateways/bank-pulse/scan").json()["data"]
    assert rows and all(r["measurement_source"] == "synthetic_probe" for r in rows)


def test_fx_rates_publish_no_rate_until_a_feed_exists():
    body = client.get("/api/v1/gateways/fx-rates").json()
    assert body["is_live_quote"] is False
    assert "no FX feed is connected" in body["note"]
    for currency, row in body["data"].items():
        assert row["is_live_quote"] is False, currency
        assert row["quote_available"] is False, currency
        assert row["spot_rate_inr"] is None, currency
        assert row["hedged_7d_forward_inr"] is None, currency
        assert row["annualized_volatility"] is None, currency
        assert row["spread_basis_points"] is None, currency
        assert row["rates_as_of"] is None, currency
        assert "no FX feed connected" in row["rate_source"], currency


def test_eval_metrics_are_empty_until_a_suite_runs():
    data = client.get("/api/v1/eval/metrics").json()["data"]
    assert data["overall_health"] in {"NOT_EVALUATED", "OPTIMAL", "NEEDS_REVIEW"}
    if data["total_evaluated_turns"] == 0:
        assert data["overall_health"] == "NOT_EVALUATED"
        assert data["ragas_suite"]["faithfulness"] is None
        assert data["ragas_suite"]["benchmark_status"] == "NO_RUNS"
        assert data["last_evaluation_timestamp"] is None
        assert data["deepeval_suite"]["pii_preservation"] is None
        assert data["langgraph_crewai_suite"]["mean_convergence_steps"] is None


def test_eval_traces_are_empty_until_a_suite_runs():
    data = client.get("/api/v1/eval/traces", headers=_operator()).json()["data"]
    assert data["total_traces"] == len(data["traces"])


def test_run_suite_scores_recorded_turns_or_says_there_are_none():
    body = client.post("/api/v1/eval/run-suite", json={"sample_size": 5}).json()
    traces = body["data"]["recent_traces"]
    assert body["recorded_turns_scored"] == sum(1 for t in traces if t["input_kind"] == "recorded_voice_turn")
    if body["recorded_turns_scored"] == 0:
        assert traces == []
        assert body["input_source"] == "none recorded"
        assert "nothing was evaluated" in body["message"]


def test_scripted_fixture_only_runs_when_asked_and_is_labelled():
    body = client.post("/api/v1/eval/run-suite", json={"sample_size": 5, "include_scripted_fixture": True}).json()
    kinds = {t["input_kind"] for t in body["data"]["recent_traces"]}
    assert "scripted_fixture" in kinds
    fixture = next(t for t in body["data"]["recent_traces"] if t["input_kind"] == "scripted_fixture")
    assert fixture["ragas"]["context_precision"] is None
