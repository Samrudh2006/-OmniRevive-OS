"""Tenant isolation: one merchant's data is not readable by another's credential.

The deployment holds several merchants' ledger rows in one database. Isolation
is therefore a property of the read path, not of the schema. These tests put
rows in for two tenants and then try, from each tenant's credential, to read
the other's - through the listing route, through the Merkle proof route, and
with no credential at all.
"""

import time

import pytest
from fastapi.testclient import TestClient

from backend.app.audit_store import audit_store
from backend.app.config import settings
from backend.app.main import app

client = TestClient(app)

KEY_A = "tenant_key_aaaaaaaaaaaaaaaaaaaa"
KEY_B = "tenant_key_bbbbbbbbbbbbbbbbbbbb"
TENANT_A = "merchant_alpha"
TENANT_B = "merchant_beta"


def _write_row(merchant_id: str, payment_id: str):
    return audit_store.record_event(
        trace_id=f"tr_{payment_id}",
        merchant_id=merchant_id,
        payment_id=payment_id,
        event_type="payment.failed",
        failure_class="TRANSIENT_GATEWAY",
        decision={"amount": 1499.0},
        policy_verdict="ALLOWED",
        action_taken="SCHEDULE_MANDATE_RETRY",
        gateway_result={"status": "SCHEDULED"},
    )


@pytest.fixture()
def two_tenants(monkeypatch):
    monkeypatch.setattr(
        settings, "MERCHANT_TENANT_KEYS", {KEY_A: TENANT_A, KEY_B: TENANT_B}, raising=False
    )
    stamp = int(time.time() * 1000)
    pay_a = f"pay_alpha_{stamp}"
    pay_b = f"pay_beta_{stamp}"
    _write_row(TENANT_A, pay_a)
    _write_row(TENANT_B, pay_b)
    return pay_a, pay_b


def _headers(key):
    return {"X-API-Key": key}


def test_a_tenant_listing_contains_only_its_own_rows(two_tenants):
    pay_a, pay_b = two_tenants
    res = client.get("/api/v1/audit/events", headers=_headers(KEY_A), params={"limit": 500})
    assert res.status_code == 200, res.text
    events = res.json()["data"]["events"]
    merchants = {e.get("merchant_id") for e in events}
    assert merchants == {TENANT_A}, f"tenant A saw {merchants}"
    assert pay_b not in {e.get("payment_id") for e in events}


def test_naming_another_tenant_is_refused(two_tenants):
    res = client.get(
        "/api/v1/audit/events",
        headers=_headers(KEY_A),
        params={"merchant_id": TENANT_B},
    )
    assert res.status_code == 403
    assert "cross-tenant" in str(res.json()).lower()


def test_another_tenants_transaction_gets_no_proof(two_tenants):
    pay_a, pay_b = two_tenants

    own = client.get(f"/api/v1/audit/proof/{pay_a}", headers=_headers(KEY_A))
    assert own.status_code == 200, own.text
    assert own.json()["tx_id"] == pay_a

    cross = client.get(f"/api/v1/audit/proof/{pay_b}", headers=_headers(KEY_A))
    assert cross.status_code == 404, "tenant A must not learn that tenant B's payment exists"

    right_owner = client.get(f"/api/v1/audit/proof/{pay_b}", headers=_headers(KEY_B))
    assert right_owner.status_code == 200, right_owner.text


def test_no_credential_reads_no_tenant_data(two_tenants):
    pay_a, _ = two_tenants
    res = client.get(f"/api/v1/audit/proof/{pay_a}")
    assert res.status_code == 404, (
        "an unbound caller gets the sandbox, so another tenant's payment must look like a missing one"
    )
    assert "No audit event recorded" in res.text


def test_a_tenant_cannot_write_into_another_tenants_ledger(two_tenants):
    pay_a, pay_b = two_tenants
    # The pipeline binds the tenant from the credential, never from the body.
    res = client.post(
        "/api/v1/simulate/failure",
        headers=_headers(KEY_A),
        json={
            "payment_id": f"pay_write_probe_{int(time.time() * 1000)}",
            "amount": 999.0,
            "error_code": "GATEWAY_TIMEOUT",
            "error_description": "Issuing bank timed out",
            "customer_phone": "+919000000001",
            "customer_email": "probe@example.com",
            "attempt_count": 1,
        },
    )
    assert res.status_code == 200, res.text

    written = client.get("/api/v1/audit/events", headers=_headers(KEY_B), params={"limit": 500}).json()[
        "data"
    ]["events"]
    assert all(e.get("merchant_id") == TENANT_B for e in written), "tenant A's write landed in B's ledger"
