"""A recovery may only be counted if the rail that ran could actually take the money.

The deployment has one rail with a real API behind it (Razorpay) and several
that compute a plausible answer without moving anything. These tests pin three
properties:

  1. Every gateway result says which rail ran and whether that rail moves money.
  2. A configured real gateway wins over a heuristic rail for a scheduled retry.
  3. A heuristic outcome never reaches the confirmed recovery rate: only a
     verified payment.captured webhook does.
"""

import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.audit_store import audit_store
from backend.app.services import telemetry_service

client = TestClient(app)


def _ledger_row(payment_id: str):
    for event in audit_store.get_events(limit=500):
        if event.get("payment_id") == payment_id:
            return event
    raise AssertionError(f"no ledger row for {payment_id}")


def test_a_heuristic_rail_says_it_moves_no_money():
    from backend.app.gateways.multi_rail_router import MultiRailRouter

    router = MultiRailRouter()
    result = router.schedule_mandate_retry(
        mandate_id="man_heuristic", amount=1499.0, scheduled_epoch=time.time() + 60
    )
    assert result["moves_money"] is False
    assert result["rail_kind"] == "HEURISTIC"
    assert result["rail"] == "NeobankMandateAdapter"


def test_a_configured_gateway_wins_over_the_heuristic_rail(monkeypatch):
    from backend.app.gateways.multi_rail_router import MultiRailRouter

    router = MultiRailRouter()
    razorpay = router.adapters["razorpay"]
    monkeypatch.setattr(razorpay, "client", object(), raising=False)
    monkeypatch.setattr(
        razorpay,
        "schedule_mandate_retry",
        lambda **kwargs: {"success": True, "status": "SCHEDULED_WITH_PROVIDER", "gateway": "razorpay"},
        raising=False,
    )

    result = router.schedule_mandate_retry(
        mandate_id="man_real", amount=1499.0, scheduled_epoch=time.time() + 60
    )
    assert result["rail"] == "RazorpayTestAdapter", "a real gateway must beat the heuristic rail"
    assert result["rail_kind"] == "REAL_GATEWAY"
    assert result["moves_money"] is True


def test_the_ledger_records_the_rail_that_ran_and_a_heuristic_never_confirms():
    with telemetry_service._STATS_LOCK:
        telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"] = 0
        telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_gmv_inr"] = 0.0

    payment_id = f"pay_rail_{int(time.time() * 1000)}"
    res = client.post(
        "/api/v1/simulate/failure",
        json={
            "payment_id": payment_id,
            "amount": 1499.0,
            "error_code": "GATEWAY_TIMEOUT",
            "error_description": "Issuing bank timed out",
            "customer_phone": "+919000000001",
            "customer_email": "rail@example.com",
            "attempt_count": 1,
        },
    )
    assert res.status_code == 200, res.text
    gateway_result = res.json()["data"]["gateway_result"]

    assert gateway_result["rail"] in {"NeobankMandateAdapter", "RazorpayTestAdapter"}
    assert gateway_result["rail_kind"] in {"HEURISTIC", "REAL_GATEWAY", "REAL_GATEWAY_UNCONFIGURED"}
    assert "moves_money" in gateway_result

    row = _ledger_row(payment_id)
    recorded = row["gateway_result"]
    if isinstance(recorded, str):
        recorded = json.loads(recorded)
    assert recorded.get("rail") == gateway_result["rail"], "the ledger keeps the rail, not just the response"
    assert recorded.get("rail_kind") == gateway_result["rail_kind"]

    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert kpis["payment_confirmed_count"] == 0
    # The rate label depends on whether this process has any real initiated
    # recoveries at all: with none, the deployment says so rather than printing
    # 0.00%, which would read as a measured zero. Either way a scheduled retry
    # on any rail is not a recovery, which is what this asserts.
    assert kpis["net_recovery_rate"] in {"0.00%", "unavailable (no recoveries initiated yet)"}, (
        "a scheduled retry on any rail is not a recovery"
    )
