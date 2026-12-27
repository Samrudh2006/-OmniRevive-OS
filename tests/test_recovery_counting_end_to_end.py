"""Prove the counting path end to end: what moves the recovery rate, and what does not.

The deployment has no Razorpay credential, so the gateway call cannot reach a
real payment provider from here. These tests stand a test double in for the
gateway inside the test process only. Nothing in backend/app knows it exists,
and the dashboard keeps counting only what the ledger records.

Two properties are proved:
  1. Retries that execute but never confirm leave the rate at 0.00% over a real
     denominator. A retry is not a recovery.
  2. When a signed payment.captured webhook arrives for a known subset, the
     rate moves to exactly that subset over the denominator, and the confirmed
     amount is the sum of the captured payments.
"""

import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient

import backend.app.gateways as gateways_module
from backend.app.config import settings
from backend.app.main import app
from backend.app.services import retry_scheduler as scheduler
from backend.app.services import telemetry_service

client = TestClient(app)

TOTAL_FAILURES = 10
CAPTURED_SUBSET = 4
AMOUNT_PAISE = 100000  # ₹1,000.00 per payment


class FakeGateway:
    """Test double for the Razorpay adapter: executes, never confirms."""

    name = "test_double"

    def __init__(self):
        self.executed = []

    def execute_scheduled_retry(self, payment_id, amount, attempt_count=1):
        self.executed.append(payment_id)
        return {
            "success": True,
            "status": "LINK_CREATED",
            "gateway": self.name,
            "payment_link_id": f"plink_{payment_id[-8:]}",
            "short_url": f"https://rzp.test/i/{payment_id[-8:]}",
            "attempt_count": attempt_count,
        }


def _sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _reset_counters():
    with telemetry_service._STATS_LOCK:
        for key in (
            "recovery_initiated_count",
            "recovery_initiated_gmv_inr",
            "payment_confirmed_count",
            "payment_confirmed_gmv_inr",
            "at_risk_gmv_ingested_inr",
        ):
            telemetry_service.LIVE_TELEMETRY_STATS[key] = 0 if key.endswith("count") else 0.0


def _post_failure(payment_id: str):
    body = json.dumps(
        {
            "event": "payment.failed",
            "id": f"evt_{payment_id}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "amount": AMOUNT_PAISE,
                        "currency": "INR",
                        "status": "failed",
                        "error_code": "GATEWAY_TIMEOUT",
                        "error_description": "Issuing bank timed out",
                        "notes": {"merchant_id": "default_merchant"},
                    }
                }
            },
        }
    ).encode()
    res = client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(body, settings.RAZORPAY_WEBHOOK_SECRET),
            "X-Razorpay-Event-Time": str(int(time.time())),
        },
    )
    assert res.status_code == 202, res.text
    return res.json()


def _post_capture(payment_id: str):
    body = json.dumps(
        {
            "event": "payment.captured",
            "id": f"evt_cap_{payment_id}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "amount": AMOUNT_PAISE,
                        "currency": "INR",
                        "status": "captured",
                        "notes": {"merchant_id": "default_merchant"},
                    }
                }
            },
        }
    ).encode()
    res = client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(body, settings.RAZORPAY_WEBHOOK_SECRET),
            "X-Razorpay-Event-Time": str(int(time.time())),
        },
    )
    assert res.status_code == 202, res.text
    return res.json()


def _summary():
    res = client.get("/api/v1/dashboard/summary")
    assert res.status_code == 200, res.text
    return res.json()["data"]["kpis"]


@pytest.fixture()
def ten_failures(monkeypatch):
    """Ten real ingestions through the signed webhook, then the retry worker runs."""
    _reset_counters()
    fake = FakeGateway()
    monkeypatch.setattr(gateways_module, "default_gateway", fake, raising=False)

    stamp = int(time.time() * 1000)
    payment_ids = [f"pay_count_{stamp}_{i}" for i in range(TOTAL_FAILURES)]
    for pid in payment_ids:
        _post_failure(pid)

    # The queue delays retries by design; run the worker far enough ahead that
    # every scheduled row is due, exactly as it would be 45 minutes from now.
    outcome = scheduler.run_due_retries_once(now=time.time() + 7200, limit=50)
    return fake, payment_ids, outcome


def test_retries_that_never_confirm_do_not_move_the_rate(ten_failures):
    fake, payment_ids, outcome = ten_failures

    assert set(payment_ids).issubset(set(fake.executed)), "every scheduled retry reached the gateway"
    assert outcome["claimed"] >= TOTAL_FAILURES
    assert all(o["executed"] for o in outcome["outcomes"])

    kpis = _summary()
    assert kpis["recovery_initiated_count"] == TOTAL_FAILURES
    assert kpis["payment_confirmed_count"] == 0
    assert kpis["net_recovery_rate"] == "0.00%", "an executed retry is not a recovery"
    assert kpis["net_confirmed_recovery_rate_pct"] == 0.0


def test_a_signed_capture_moves_the_rate_to_the_confirmed_share(ten_failures):
    fake, payment_ids, outcome = ten_failures
    assert all(o["executed"] for o in outcome["outcomes"])

    confirmed = payment_ids[:CAPTURED_SUBSET]
    for pid in confirmed:
        result = _post_capture(pid)
        assert result["data"]["status"] == "payment_confirmed"

    kpis = _summary()
    expected_rate = round((CAPTURED_SUBSET / TOTAL_FAILURES) * 100.0, 2)
    assert kpis["payment_confirmed_count"] == CAPTURED_SUBSET
    assert kpis["net_confirmed_recovery_rate_pct"] == expected_rate
    assert kpis["net_recovery_rate"] == f"{expected_rate:.2f}%"
    assert kpis["payment_confirmed_recovered_gmv_inr"] == pytest.approx(
        CAPTURED_SUBSET * (AMOUNT_PAISE / 100.0), rel=1e-6
    )
    assert kpis["recovery_initiated_count"] == TOTAL_FAILURES, "the denominator is unchanged by a capture"


def test_a_duplicate_capture_is_not_counted_twice(ten_failures):
    fake, payment_ids, _ = ten_failures
    pid = payment_ids[0]

    first = _post_capture(pid)
    assert first["data"]["status"] == "payment_confirmed"
    second = _post_capture(pid)
    assert second["data"]["status"] == "ignored_duplicate"

    kpis = _summary()
    assert kpis["payment_confirmed_count"] == 1
    assert kpis["net_confirmed_recovery_rate_pct"] == round((1 / TOTAL_FAILURES) * 100.0, 2)


def test_the_queue_records_what_the_worker_did(ten_failures):
    fake, payment_ids, _ = ten_failures
    stats = scheduler.retry_scheduler.stats()
    by_status = stats["by_status"]
    assert by_status.get("EXECUTED", {}).get("count", 0) >= TOTAL_FAILURES
    assert by_status.get("PENDING", {}).get("count", 0) == 0, "nothing left claimed or stuck"
