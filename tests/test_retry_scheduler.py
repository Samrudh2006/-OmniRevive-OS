"""The scheduled-retry queue is the step that actually executes a recovery.

These tests pin the three things that make it real rather than decorative: the
row is durable, it is claimed exactly once, and an execution that did not happen
is recorded as a failure instead of being counted as a recovery.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.config import settings
from backend.app.services import retry_scheduler as scheduler_module


@pytest.fixture()
def scheduler(tmp_path, monkeypatch):
    db_path = str(tmp_path / "retry.db")
    monkeypatch.setattr(settings, "DATABASE_PATH", db_path, raising=False)
    instance = scheduler_module.RetryScheduler(db_path=db_path)
    monkeypatch.setattr(scheduler_module, "retry_scheduler", instance)
    return instance


def test_schedule_is_durable_and_idempotent(scheduler):
    due = 1_800_000_000.0
    first = scheduler.schedule("pay_1", "merchant_1", 2499.0, due, attempt_count=1)
    assert first["created"] is True
    assert first["status"] == scheduler_module.PENDING

    again = scheduler.schedule("pay_1", "merchant_1", 2499.0, due, attempt_count=1)
    assert again["created"] is False
    assert again["retry_id"] == first["retry_id"]

    # A second instance on the same database sees the row: the queue is in
    # SQLite, not in memory, so a restart does not lose a scheduled retry.
    reopened = scheduler_module.RetryScheduler(db_path=scheduler.db_path)
    row = reopened.get(first["retry_id"])
    assert row is not None
    assert row["status"] == scheduler_module.PENDING
    assert row["payment_id"] == "pay_1"


def test_claim_due_takes_each_row_once(scheduler):
    now = 1_800_000_000.0
    scheduler.schedule("pay_due", "m", 100.0, now - 60)
    scheduler.schedule("pay_later", "m", 100.0, now + 3600)

    claimed = scheduler.claim_due(now=now)
    assert [row["payment_id"] for row in claimed] == ["pay_due"]

    # The same row is not handed out twice.
    assert scheduler.claim_due(now=now) == []


def test_execution_without_credentials_is_recorded_as_a_failure(scheduler, monkeypatch):
    now = 1_800_000_000.0
    queued = scheduler.schedule("pay_nocreds", "merchant_9", 2499.0, now - 1)

    recorded = []

    def fake_record_event(**kwargs):
        recorded.append(kwargs)
        return {"event_id": "evt_test"}

    monkeypatch.setattr(scheduler_module.audit_store, "record_event", fake_record_event)

    result = scheduler_module.run_due_retries_once(now=now)

    assert result["claimed"] == 1
    assert result["outcomes"][0]["executed"] is False
    row = scheduler.get(queued["retry_id"])
    assert row["status"] == scheduler_module.FAILED
    assert "RAZORPAY" in (row["last_error"] or "").upper()
    assert recorded and recorded[0]["event_type"] == "retry.failed"


def test_execution_with_a_working_gateway_marks_executed(scheduler, monkeypatch):
    now = 1_800_000_000.0
    queued = scheduler.schedule("pay_ok", "merchant_2", 500.0, now - 1)

    class FakeGateway:
        def execute_scheduled_retry(self, payment_id, amount, attempt_count=1):
            return {"success": True, "status": "RETRY_LINK_ISSUED", "payment_id": payment_id}

    monkeypatch.setattr("backend.app.gateways.default_gateway", FakeGateway(), raising=False)
    recorded = []
    monkeypatch.setattr(
        scheduler_module.audit_store, "record_event", lambda **kwargs: recorded.append(kwargs) or {"event_id": "evt_ok"}
    )

    result = scheduler_module.run_due_retries_once(now=now)

    assert result["outcomes"][0]["executed"] is True
    row = scheduler.get(queued["retry_id"])
    assert row["status"] == scheduler_module.EXECUTED
    assert row["gateway_status"] == "RETRY_LINK_ISSUED"
    assert recorded[0]["event_type"] == "retry.executed"


def test_schedule_carries_the_delivery_kind_and_is_readable_per_merchant(scheduler):
    """A queued retry remembers whether the delivery that caused it was test traffic.

    Without this a test merchant's retry is indistinguishable from a real one in
    its own ledger, which is the same mistake the failure path made.
    """
    due = 1_800_000_000.0
    queued = scheduler.schedule("pay_test_1", "merchant_test", 1499.0, due, delivery_kind="TEST")
    scheduler.schedule("pay_real_1", "merchant_real", 899.0, due, delivery_kind=None)

    reopened = scheduler_module.RetryScheduler(db_path=scheduler.db_path)
    row = reopened.get(queued["retry_id"])
    assert row["delivery_kind"] == "TEST"

    mine = reopened.list_for_merchant("merchant_test")
    assert [r["payment_id"] for r in mine] == ["pay_test_1"]
    assert reopened.pending_count("merchant_test") == 1
    assert reopened.pending_count("merchant_real") == 1
    assert reopened.pending_count("merchant_absent") == 0


def test_a_database_from_before_the_delivery_kind_column_is_migrated(tmp_path, monkeypatch):
    """The deployed database predates the column, so opening it must add it."""
    import sqlite3

    db_path = str(tmp_path / "old.db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE scheduled_retries (
            retry_id TEXT PRIMARY KEY, payment_id TEXT NOT NULL, merchant_id TEXT NOT NULL,
            amount REAL NOT NULL, attempt_count INTEGER NOT NULL, strategy TEXT NOT NULL,
            due_epoch REAL NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL,
            claimed_at REAL, executed_at REAL, gateway_status TEXT, gateway_payload TEXT,
            last_error TEXT
        )
        """
    )
    conn.commit()
    conn.close()

    instance = scheduler_module.RetryScheduler(db_path=db_path)
    queued = instance.schedule("pay_old", "merchant_old", 500.0, 1_800_000_000.0, delivery_kind="TEST")
    assert instance.get(queued["retry_id"])["delivery_kind"] == "TEST"


def test_execution_records_the_delivery_kind_in_the_ledger(scheduler, monkeypatch):
    """The retry row in the audit ledger says whether it came from test traffic."""
    recorded = {}

    class _Store:
        def record_event(self, **kwargs):
            recorded.update(kwargs)
            return {"ok": True}

    monkeypatch.setattr(scheduler_module, "audit_store", _Store())
    row = {
        "retry_id": "rty_kind0001",
        "payment_id": "pay_kind_1",
        "merchant_id": "merchant_kind",
        "amount": 1000.0,
        "attempt_count": 1,
        "strategy": "DELAYED_RETRY",
        "delivery_kind": "TEST",
    }
    scheduler_module.execute_due_retry(row)
    assert recorded["decision"]["delivery_kind"] == "TEST"
