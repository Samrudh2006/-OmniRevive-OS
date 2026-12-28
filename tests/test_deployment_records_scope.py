"""Records that belong to the deployment, and records that belong to a merchant.

Found by probing all 91 GET paths on the live deployment with no credential on
28 Dec 2026. Every one of these answered a stranger with tenant data: the Merkle
inclusion proof (an existence oracle for any payment id), the promise-to-pay
list, the dispatch list, the log ring buffer and the evaluation history.
"""

from fastapi.testclient import TestClient

from backend.app.audit_store import audit_store
from backend.app.config import settings
from backend.app.main import app
from backend.app.services.merchant_registry import merchant_registry
from backend.app.services.telemetry_service import log_system_event

client = TestClient(app)
OPERATOR = {"X-API-Key": settings.API_AUTH_KEY}


def _register(name: str) -> dict:
    res = client.post(
        "/api/v1/merchants/register",
        json={"name": name, "email": f"{name.lower().replace(' ', '-')}@example.com"},
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


def _record(merchant_id: str, payment_id: str) -> None:
    audit_store.record_event(
        trace_id=f"tr_{payment_id}",
        merchant_id=merchant_id,
        payment_id=payment_id,
        event_type="test.event",
        failure_class="TEST",
        decision={"probe": True},
        policy_verdict="ALLOWED",
        action_taken="TEST_SCOPE",
    )


# ---- the inclusion proof is not an existence oracle ----
def test_an_anonymous_proof_covers_the_sandbox_and_nothing_else():
    """No key proves sandbox rows; a merchant's row is not even acknowledged."""
    assert client.get("/api/v1/audit/proof/pay_anything").status_code == 404
    real = _register("Proof Real")
    merchant_registry.set_test_flag(real["merchant_id"], False)
    _record(real["merchant_id"], "pay_proof_real")
    assert client.get("/api/v1/audit/proof/pay_proof_real").status_code == 404, (
        "an anonymous caller must not be able to tell that another merchant's payment exists"
    )


def test_a_merchant_proves_its_own_row_and_cannot_prove_another():
    mine = _register("Proof Alpha")
    theirs = _register("Proof Beta")
    _record(mine["merchant_id"], "pay_proof_alpha")
    _record(theirs["merchant_id"], "pay_proof_beta")

    own = client.get("/api/v1/audit/proof/pay_proof_alpha", headers={"X-API-Key": mine["api_key"]})
    assert own.status_code == 200, own.text

    other = client.get("/api/v1/audit/proof/pay_proof_beta", headers={"X-API-Key": mine["api_key"]})
    assert other.status_code == 404, "another merchant's payment id must look like a missing one"


# ---- records with no tenant field: operator only ----
def test_the_ptp_list_needs_the_operator_key():
    assert client.get("/api/v1/ptp/active").status_code == 401
    merchant = _register("PTP Merchant")
    assert client.get("/api/v1/ptp/active", headers={"X-API-Key": merchant["api_key"]}).status_code == 403
    assert client.get("/api/v1/ptp/active", headers=OPERATOR).status_code == 200


def test_the_dispatch_list_needs_the_operator_key():
    assert client.get("/api/v1/communication/recent").status_code == 401
    merchant = _register("Dispatch Merchant")
    assert client.get("/api/v1/communication/recent", headers={"X-API-Key": merchant["api_key"]}).status_code == 403
    assert client.get("/api/v1/communication/recent", headers=OPERATOR).status_code == 200


def test_a_single_dispatch_needs_the_operator_key():
    assert client.get("/api/v1/communication/dispatch_does_not_exist").status_code == 401


def test_the_evaluation_history_needs_the_operator_key():
    assert client.get("/api/v1/eval/traces").status_code == 401
    assert client.get("/api/v1/eval/traces", headers=OPERATOR).status_code == 200


# ---- the log ring buffer: gated, and filtered per merchant ----
def test_an_anonymous_log_read_gets_only_lines_that_name_nobody():
    log_system_event("INFO", "RetryScheduler", "Scheduled DELAYED_RETRY for pay_anon_log_001 at T+45m")
    res = client.get("/api/v1/logs/recent", params={"limit": 200})
    assert res.status_code == 200, res.text
    assert "pay_anon_log_001" not in res.text


def test_a_merchant_does_not_see_a_log_line_naming_another_merchants_payment():
    mine = _register("Log Alpha")
    theirs = _register("Log Beta")
    log_system_event("INFO", "RetryScheduler", "Scheduled DELAYED_RETRY for pay_log_beta_001 at T+45m")

    seen = client.get("/api/v1/logs/recent", params={"limit": 200}, headers={"X-API-Key": mine["api_key"]})
    assert seen.status_code == 200, seen.text
    text = seen.text
    assert "pay_log_beta_001" not in text, "another merchant's payment id must not appear"

    everything = client.get("/api/v1/logs/recent", params={"limit": 200}, headers=OPERATOR)
    assert everything.status_code == 200
    assert "pay_log_beta_001" in everything.text, "the operator still sees the deployment's log"
