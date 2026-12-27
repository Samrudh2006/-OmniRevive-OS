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
    depth_before = float(line_before.split()[-1])
    depth_after = float(line_after.split()[-1])
    assert depth_after >= depth_before + 1, "a queued row must show up as pending"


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
    assert "Counted since this process started" in window["note"]
    assert window["counted_since"].endswith("IST")


def test_an_ephemeral_disk_makes_the_dashboard_admit_the_reset(monkeypatch):
    import backend.app.routes.system as system_routes

    monkeypatch.setattr(
        system_routes, "_check_persistence", lambda: {"mode": "local_only", "ephemeral_disk_risk": True}
    )
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    window = kpis["measurement_window"]
    assert window["durable_across_deploy"] is False
    assert "deploy discards it" in window["note"], "a zero after a wipe must not read as a measurement"


def test_ephemeral_storage_is_flagged_without_an_environment_label(monkeypatch):
    """A deploy discards a container-disk database whatever ENVIRONMENT says."""
    import backend.app.routes.system as system_routes

    monkeypatch.setattr(system_routes.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(system_routes.settings, "DATABASE_PATH", "recovery_audit.db")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    probe = system_routes._check_persistence()
    assert probe["persistent_storage_configured"] is False
    assert probe["ephemeral_disk_risk"] is True
