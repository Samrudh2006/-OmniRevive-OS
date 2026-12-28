"""The metrics endpoint must carry the numbers a stranger could audit, not just liveness.

A recovery rate is only worth something if the counts behind it are exposed and
tagged by what actually happened. These tests read the exposition the deployment
serves and check that the retry queue shows up in it: how many rows are waiting,
and how many executed, split by whether the rail that ran could move money.
"""

import re
import time

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import retry_scheduler as scheduler
from backend.app.services import telemetry_service

client = TestClient(app)


def _exposition():
    res = client.get("/metrics")
    assert res.status_code == 200, res.text
    return res.text


def _sample(text, name):
    for line in text.splitlines():
        if line.startswith(name + "{") or line.startswith(name + " "):
            return line
    return ""


def test_queue_depth_is_exposed_and_moves_with_the_queue():
    before = _exposition()
    line_before = _sample(before, "omnirevive_scheduled_retries_pending")
    assert line_before, "the queue depth must be in the exposition"

    scheduler.retry_scheduler.schedule(
        payment_id=f"pay_metrics_{int(time.time() * 1000)}",
        merchant_id="default_merchant",
        amount=499.0,
        due_epoch=time.time() + 3600,
        attempt_count=1,
        strategy="DELAYED_RETRY",
    )
    scheduler.run_due_retries_once(now=time.time())  # a pass publishes the depth

    line_after = _sample(_exposition(), "omnirevive_scheduled_retries_pending")
    depth_after = float(line_after.split()[-1])
    expected = scheduler.retry_scheduler.stats()["by_status"].get("PENDING", {}).get("count", 0)
    assert depth_after == expected, "the published depth must be the queue's own pending count"
    assert depth_after >= 1, "a queued row must show up as pending"


def test_an_executed_retry_is_counted_with_its_rail():
    text_before = _exposition()
    payment_id = f"pay_metrics_exec_{int(time.time() * 1000)}"
    scheduler.retry_scheduler.schedule(
        payment_id=payment_id,
        merchant_id="default_merchant",
        amount=499.0,
        due_epoch=time.time() - 1,
        attempt_count=1,
        strategy="DELAYED_RETRY",
    )
    outcome = scheduler.run_due_retries_once(now=time.time() + 60, limit=25)
    assert outcome["claimed"] >= 1

    text_after = _exposition()
    pattern = re.compile(r"omnirevive_scheduled_retries_total\{[^}]*rail_kind=\"([A-Z_]+)\"[^}]*\}\s+([0-9.]+)")
    matches = pattern.findall(text_after)
    assert matches, "executed retries must be counted with the rail that ran them"
    kinds = {kind for kind, _ in matches}
    assert kinds <= {"REAL_GATEWAY", "REAL_GATEWAY_UNCONFIGURED", "HEURISTIC", "UNKNOWN"}

    total_before = sum(float(v) for _, v in pattern.findall(text_before))
    total_after = sum(float(v) for _, v in pattern.findall(text_after))
    assert total_after > total_before, "the execution must move the counter"


def test_the_confirmed_rate_is_published_as_a_count_not_a_claim():
    text = _exposition()
    assert _sample(text, "omnirevive_payment_confirmed_count") or "omnirevive_payment_confirmed" in text
    # The rate itself is derived at read time from initiated and confirmed, so
    # the exposition carries the two counts a reader needs to check it.
    assert "omnirevive_recovery_requests_total" in text


def test_the_dashboard_says_when_counting_started():
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    window = kpis["measurement_window"]
    assert window["counted_since_epoch"] > 0
    assert window["note"].startswith(("Counted from this deployment's ledger", "Counted since this process started"))
    assert window["counted_since"].endswith("IST")


def test_an_ephemeral_disk_makes_the_dashboard_admit_the_reset(monkeypatch):
    import backend.app.routes.system as system_routes

    monkeypatch.setattr(
        system_routes, "_check_persistence", lambda: {"mode": "local_only", "ephemeral_disk_risk": True}
    )
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    window = kpis["measurement_window"]
    assert window["durable_across_deploy"] is False
    assert "not guaranteed to survive a deploy" in window["note"], (
        "the note must not claim a wipe the deployment cannot prove"
    )


def test_ephemeral_storage_is_flagged_without_an_environment_label(monkeypatch):
    """A deploy discards a container-disk database whatever ENVIRONMENT says."""
    import backend.app.routes.system as system_routes

    monkeypatch.setattr(system_routes.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(system_routes.settings, "DATABASE_PATH", "recovery_audit.db")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    probe = system_routes._check_persistence()
    assert probe["persistent_storage_configured"] is False
    assert probe["ephemeral_disk_risk"] is True


def test_counters_survive_a_restart_by_reading_the_ledger():
    """A restart used to zero the counters while the ledger still had every row."""
    from backend.app.audit_store import audit_store
    from backend.app.services.telemetry_service import (
        LIVE_TELEMETRY_STATS,
        seed_counters_from_ledger,
    )

    stamp = int(time.time() * 1000)
    failed_id = f"pay_seed_failed_{stamp}"
    captured_id = f"pay_seed_captured_{stamp}"
    audit_store.record_event(
        trace_id=f"tr_{failed_id}", merchant_id="default_merchant", payment_id=failed_id,
        event_type="payment.failed", failure_class="TRANSIENT_GATEWAY",
        decision={"amount": 1000.0}, policy_verdict="ALLOWED",
        action_taken="SCHEDULE_MANDATE_RETRY", gateway_result={"status": "SCHEDULED"},
    )
    audit_store.record_event(
        trace_id=f"tr_{captured_id}", merchant_id="default_merchant", payment_id=captured_id,
        event_type="payment.captured", failure_class="NONE",
        decision={"recovery_stage": "PAYMENT_CONFIRMED"}, policy_verdict="CONFIRMED",
        action_taken="RECORD_PAYMENT_CONFIRMED", gateway_result={"amount_inr": 1000.0, "status": "captured"},
    )

    with telemetry_service._STATS_LOCK:
        LIVE_TELEMETRY_STATS["recovery_initiated_count"] = 0
        LIVE_TELEMETRY_STATS["payment_confirmed_count"] = 0

    seeded = seed_counters_from_ledger(audit_store.get_events(limit=5000))
    assert seeded["recovery_initiated_count"] >= 1
    assert seeded["payment_confirmed_count"] >= 1
    assert seeded["payment_confirmed_gmv_inr"] >= 1000.0
    assert LIVE_TELEMETRY_STATS["payment_confirmed_count"] == seeded["payment_confirmed_count"]

    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert kpis["payment_confirmed_count"] >= 1
    assert kpis["net_confirmed_recovery_rate_pct"] is not None, "a restarted process still knows its rate"


def test_the_window_says_which_claim_it_is_making():
    """"Since this process started" and "since the ledger began" are different claims."""
    from backend.app.audit_store import audit_store
    from backend.app.services.telemetry_service import seed_counters_from_ledger

    seed_counters_from_ledger(audit_store.get_events(limit=5000))
    window = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]["measurement_window"]
    assert window["counted_basis"] in {"ledger", "process"}
    if window["counted_basis"] == "ledger":
        assert "ledger" in window["note"] and "begins at" in window["note"]
    else:
        assert "no ledger rows behind it yet" in window["note"]


def test_the_ledger_records_each_boot():
    """How many times the process started, and whether data was there at boot."""
    from backend.app.audit_store import audit_store

    from backend.app.services.telemetry_service import record_boot

    # The suite does not record a boot on every app start (that would write into
    # other tests' ledger state), so the record is written here as a deployment
    # would write it.
    record_boot(len(audit_store.get_events(limit=50)), {"recovery_initiated_count": 0})

    boots = [e for e in audit_store.get_events(limit=500) if e.get("event_type") == "deployment.boot"]
    assert boots, "a boot must leave a record, or the deploy boundary is unobservable"
    decision = boots[0].get("decision")
    if isinstance(decision, str):
        import json as _json
        decision = _json.loads(decision)
    assert "ledger_events_at_boot" in decision

    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert kpis["boots_recorded"] >= 1
    assert kpis["last_boot_at"] and kpis["last_boot_at"].endswith("IST")


def test_the_at_risk_amount_is_published_as_a_number():
    """The console tiles read the number, not the formatted string."""
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert "at_risk_gmv_inr" in kpis
    assert isinstance(kpis["at_risk_gmv_inr"], (int, float))
