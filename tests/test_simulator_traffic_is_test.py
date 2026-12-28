"""The demo simulator's traffic is test traffic, and the real count stays honest.

`POST /api/v1/simulate/failure` runs the real recovery pipeline with no gateway
behind it. It used to land under `merchant_123`, which is not in the merchant
registry, so `is_test_merchant` was False and the call moved the *real* initiated
count - anyone with curl could inflate the number the launch is trying to prove.
"""

from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.app.services.telemetry_service import get_measured_telemetry_snapshot

client = TestClient(app)
OPERATOR = {"X-API-Key": settings.API_AUTH_KEY}


def _counts():
    snapshot = get_measured_telemetry_snapshot()
    return snapshot["recovery_initiated_count"], snapshot["recovery_initiated_test_count"]


def test_an_anonymous_simulation_moves_the_test_count_not_the_real_one():
    real_before, test_before = _counts()
    res = client.post(
        "/api/v1/simulate/failure",
        json={
            "payment_id": "pay_simulator_scope_001",
            "amount": 1499.0,
            "error_code": "GATEWAY_TIMEOUT",
            "error_description": "Bank gateway timeout on HDFC node",
        },
    )
    assert res.status_code == 200, res.text
    real_after, test_after = _counts()

    assert real_after == real_before, "a simulated failure must not move the real initiated count"
    assert test_after >= test_before, "it is counted, and counted as test traffic"


def test_the_simulated_ledger_row_is_stamped_test():
    res = client.post(
        "/api/v1/simulate/failure",
        json={"payment_id": "pay_simulator_scope_002", "amount": 999.0, "error_code": "GATEWAY_TIMEOUT"},
    )
    assert res.status_code == 200, res.text

    events = client.get("/api/v1/audit/events", params={"limit": 20}, headers=OPERATOR).json()["data"]["events"]
    mine = [e for e in events if e["payment_id"] == "pay_simulator_scope_002"]
    assert mine, "the simulated failure is in the ledger"
    assert (mine[0]["decision"] or {}).get("delivery_kind") == "TEST"
