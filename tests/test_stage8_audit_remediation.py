"""
Verification Suite for Post-Audit Critical Fixes:
1. Recovered GMV separation (Initiated vs Payment-Confirmed Captured vs Settled)
2. Official Rust Cedar Policy Engine (cedarpy) runtime evaluation & policy validation
3. Cryptographic Webhook Tenant Identity resolution (rejecting unsigned X-Merchant-Id spoofing)
4. Persistence readiness reporting (/health/ready checks.persistence)
5. Measured Dashboard KPI telemetry (no permanent static 100% / All Systems Operational lies)
"""

import asyncio
import hashlib
import hmac
import json
import time
from fastapi.testclient import TestClient

from aws.cedar.cedar_engine import get_cedar_engine
from backend.app.config import settings
from backend.app.main import app
from backend.app.services.recovery_execution_service import execute_recovery_pipeline
from backend.app.services.telemetry_service import (
    RECOVERY_INITIATED_GMV_INR,
    PAYMENT_CONFIRMED_RECOVERED_GMV_INR,
    SETTLEMENT_CONFIRMED_GMV_INR,
    LIVE_TELEMETRY_STATS,
    get_measured_telemetry_snapshot,
)

client = TestClient(app)


def _sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_gmv_metrics_separate_initiation_capture_and_settlement(monkeypatch):
    # Ensure daytime IST or non-quiet-hour dispatch for this initiation check
    from backend.app.policy_engine import policy_engine
    from backend.app.schemas import PolicyVerdict

    monkeypatch.setattr(
        policy_engine,
        "evaluate",
        lambda *args, **kwargs: PolicyVerdict(
            verdict="ALLOWED",
            passed_all_gates=True,
            effective_discount=0.0,
            violated_rules=[],
        ),
    )

    init_before = RECOVERY_INITIATED_GMV_INR._value.get()
    cap_before = PAYMENT_CONFIRMED_RECOVERED_GMV_INR._value.get()
    settle_before = SETTLEMENT_CONFIRMED_GMV_INR._value.get()

    pid = f"pay_gmv_split_{int(time.time() * 1000)}"
    res = asyncio.run(
        execute_recovery_pipeline(
            trace_id=f"tr_{pid}",
            payment_id=pid,
            amount=3200.0,
            error_code="INSUFFICIENT_FUNDS",
            error_description="Insufficient funds",
            customer_phone="+919876543210",
            customer_email="buyer@example.com",
            attempt_count=1,
            metadata={"merchant_id": "default_merchant"},
        )
    )
    assert res["recovery_stage"] == "INITIATED"
    assert res["gmv_accounting"]["recovery_initiated_gmv_inr"] == 3200.0
    assert res["gmv_accounting"]["payment_confirmed_recovered_gmv_inr"] == 0.0
    assert RECOVERY_INITIATED_GMV_INR._value.get() == init_before + 3200.0
    assert PAYMENT_CONFIRMED_RECOVERED_GMV_INR._value.get() == cap_before
    assert SETTLEMENT_CONFIRMED_GMV_INR._value.get() == settle_before

    # Payment capture webhook increments payment_confirmed_recovered_gmv_inr ONLY
    cap_body = json.dumps({
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": pid, "amount": 320000}}},
    }).encode()
    cap_sig = _sign(cap_body, settings.RAZORPAY_WEBHOOK_SECRET)
    r_cap = client.post(
        "/api/v1/webhooks/razorpay",
        content=cap_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": cap_sig,
            "X-Razorpay-Event-Time": str(int(time.time())),
        },
    )
    assert r_cap.status_code == 202
    assert r_cap.json()["data"]["status"] == "payment_confirmed"
    assert PAYMENT_CONFIRMED_RECOVERED_GMV_INR._value.get() == cap_before + 3200.0
    assert SETTLEMENT_CONFIRMED_GMV_INR._value.get() == settle_before

    # Settlement webhook increments settlement_confirmed_gmv_inr ONLY
    settle_body = json.dumps({
        "event": "payment.settled",
        "payload": {"payment": {"entity": {"id": pid, "amount": 320000}}},
    }).encode()
    settle_sig = _sign(settle_body, settings.RAZORPAY_WEBHOOK_SECRET)
    r_set = client.post(
        "/api/v1/webhooks/razorpay",
        content=settle_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": settle_sig,
            "X-Razorpay-Event-Time": str(int(time.time())),
        },
    )
    assert r_set.status_code == 202
    assert r_set.json()["data"]["status"] == "settlement_confirmed"
    assert SETTLEMENT_CONFIRMED_GMV_INR._value.get() == settle_before + 3200.0


def test_cedar_runs_official_cedarpy_rust_runtime():
    eng = get_cedar_engine()
    assert eng.evaluator_backend == "cedarpy_official_rust"
    assert eng.rule_count == 7

    allow_res = eng.evaluate(
        principal='Agent::"FastLoopRecoveryEngine"',
        action="Action::ExecuteMandateRecovery",
        resource='RecoveryWorkflow::"pay_rust_01"',
        context={"amount_inr": 15000.0, "cedar_kill_switch": False, "quiet_hours_blocked": False},
    )
    assert allow_res.decision == "ALLOW"
    assert allow_res.evaluator_backend == "cedarpy_official_rust"
    assert allow_res.diagnostics["evaluator_backend"] == "cedarpy_official_rust"
    assert "Decision.Allow" in allow_res.diagnostics["cedarpy_decision"]


def test_webhook_rejects_unsigned_x_merchant_id_and_binds_via_signing_key(monkeypatch):
    # 1. Under global shared secret only, unsigned X-Merchant-Id must be rejected (403)
    body = json.dumps({
        "event": "payment.failed",
        "payload": {"payment": {"entity": {"id": f"pay_spoof_{int(time.time() * 1000)}", "amount": 10000}}},
    }).encode()
    sig = _sign(body, settings.RAZORPAY_WEBHOOK_SECRET)
    resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": sig,
            "X-Razorpay-Event-Time": str(int(time.time())),
            "X-Merchant-Id": "victim_enterprise",
        },
    )
    assert resp.status_code == 403

    # 2. With per-merchant webhook secrets, merchant identity is resolved strictly from HMAC key
    monkeypatch.setattr(
        settings,
        "MERCHANT_WEBHOOK_SECRETS",
        {"merch_alpha": "alpha_secret_123456", "merch_beta": "beta_secret_123456"},
    )
    alpha_body = json.dumps({
        "event": "payment.failed",
        "payload": {"payment": {"entity": {"id": f"pay_alpha_{int(time.time() * 1000)}", "amount": 25000}}},
    }).encode()
    alpha_sig = _sign(alpha_body, "alpha_secret_123456")

    ok_resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=alpha_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": alpha_sig,
            "X-Razorpay-Event-Time": str(int(time.time())),
        },
    )
    assert ok_resp.status_code == 202
    assert ok_resp.json()["data"]["merchant_id"] == "merch_alpha"
    assert ok_resp.json()["data"]["tenant_binding_source"] == "merchant_signing_key"

    # Spoofing X-Merchant-Id: merch_beta with alpha_secret signature -> 403 Forbidden
    spoof_resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=alpha_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": alpha_sig,
            "X-Razorpay-Event-Time": str(int(time.time())),
            "X-Merchant-Id": "merch_beta",
        },
    )
    assert spoof_resp.status_code == 403


def test_readiness_persistence_and_measured_dashboard_summary(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    # The database path is left as the suite configured it: a real, initialised
    # scratch database that is not a persistent mount. Pointing it at a relative
    # name made this test depend on a stray file existing in the working
    # directory, which is why it passed on a developer machine that had one and
    # failed in CI's fresh checkout.
    monkeypatch.setenv("METRICS_TOKEN", "ops-token")
    r_eph = client.get("/health/ready")
    assert r_eph.status_code == 200
    assert "ephemeral_disk_risk" not in r_eph.json()["data"]["checks"]["persistence"]
    r_eph_detail = client.get("/health/ready", headers={"X-Metrics-Token": "ops-token"})
    assert r_eph_detail.json()["data"]["checks"]["persistence"]["ephemeral_disk_risk"] is True

    # Reset telemetry snapshot fields temporarily to verify unavailable labeling at 0 events
    monkeypatch.setitem(LIVE_TELEMETRY_STATS, "trai_outreach_evaluations", 0)
    monkeypatch.setitem(LIVE_TELEMETRY_STATS, "recovery_initiated_count", 0)
    monkeypatch.setitem(LIVE_TELEMETRY_STATS, "payment_confirmed_count", 0)
    dash = client.get("/api/v1/dashboard/summary")
    assert dash.status_code == 200
    body = dash.json()["data"]
    assert body["system_status"] != "All Systems Operational"
    assert "unavailable" in body["kpis"]["trai_compliance"].lower()
    assert "unavailable" in body["kpis"]["net_recovery_rate"].lower()
    assert body["kpis"]["measurement_status"] == "MEASURED_RUNTIME_COUNTERS"
    assert body["cedar_runtime"]["evaluator_backend"] == "cedarpy_official_rust"
    assert body["simulated_benchmark_reference"]["is_simulated"] is True


def test_db_connection_registry_tracks_threads_and_epoch_resets(tmp_path):
    import gc
    import threading
    import warnings
    from backend.app import security

    db_path = str(tmp_path / "thread_registry.db")
    security.close_all_db_connections()
    assert len(security._conn_registry) == 0

    def _open_and_query():
        conn = security.get_db_connection(db_path)
        assert conn.execute("SELECT 1").fetchone()[0] == 1

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)

        # Finished worker threads remain keyed distinctly by Thread object identity until pruned
        for _ in range(2):
            t = threading.Thread(target=_open_and_query)
            t.start()
            t.join()
        assert len(security._conn_registry) == 2

        # Main-thread lookup prunes finished threads cleanly and opens main connection
        main_conn = security.get_db_connection(db_path)
        assert main_conn.execute("SELECT 1").fetchone()[0] == 1
        assert len(security._conn_registry) == 1

        # A still-alive worker thread recovers cleanly after close_all_db_connections()
        ready = threading.Event()
        proceed = threading.Event()
        worker_results = []

        def _live_worker():
            c1 = security.get_db_connection(db_path)
            assert c1.execute("SELECT 1").fetchone()[0] == 1
            ready.set()
            assert proceed.wait(timeout=5.0)
            c2 = security.get_db_connection(db_path)
            assert c2.execute("SELECT 1").fetchone()[0] == 1
            worker_results.append(c1 is not c2)

        wt = threading.Thread(target=_live_worker)
        wt.start()
        assert ready.wait(timeout=5.0)
        closed_count = security.close_all_db_connections()
        assert closed_count == 2
        proceed.set()
        wt.join(timeout=5.0)
        assert not wt.is_alive()
        assert worker_results == [True]

        assert security.close_all_db_connections() == 1
        gc.collect()

    assert [w for w in caught if issubclass(w.category, ResourceWarning)] == []
