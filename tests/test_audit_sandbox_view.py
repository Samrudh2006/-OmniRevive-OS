"""An anonymous caller reads the sandbox, never a merchant's rows.

The public page's console and copilot read the ledger with no key. Refusing them
outright took two panels off the page; serving them the deployment view was the
cross-tenant read this work exists to close. So an anonymous caller is served
sandbox rows only, by an explicit clause in the query, and a keyed caller gets
its own rows. Remove the clause and these tests fail.
"""

from fastapi.testclient import TestClient

from backend.app.audit_store import audit_store
from backend.app.main import app
from backend.app.services.merchant_registry import merchant_registry

client = TestClient(app)


def _record(merchant_id: str, payment_id: str, delivery_kind: str = None) -> None:
    decision = {"probe": True}
    if delivery_kind:
        decision["delivery_kind"] = delivery_kind
    audit_store.record_event(
        trace_id=f"tr_{payment_id}",
        merchant_id=merchant_id,
        payment_id=payment_id,
        event_type="test.event",
        failure_class="TEST",
        decision=decision,
        policy_verdict="ALLOWED",
        action_taken="TEST_SANDBOX_VIEW",
    )


def _register(name: str) -> dict:
    res = client.post(
        "/api/v1/merchants/register",
        json={"name": name, "email": f"{name.lower().replace(' ', '-')}@example.com"},
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


def _payment_ids(payload: dict) -> list:
    return [e["payment_id"] for e in payload["data"]["events"]]


def test_a_real_merchants_row_is_absent_anonymously_and_present_with_its_key():
    """The seeded row: a merchant promoted to real, with an unstamped row."""
    real = _register("Real Sandbox")
    assert merchant_registry.set_test_flag(real["merchant_id"], False) is True
    _record(real["merchant_id"], "pay_real_seed")
    _record(real["merchant_id"], "pay_real_seed_stamped_test", delivery_kind="TEST")

    anonymous = client.get("/api/v1/audit/events", params={"limit": 500})
    assert anonymous.status_code == 200, anonymous.text
    body = anonymous.json()
    assert body["data"]["view"] == "sandbox"
    assert "pay_real_seed" not in _payment_ids(body)
    assert "pay_real_seed_stamped_test" in _payment_ids(body)

    own = client.get(
        "/api/v1/audit/events",
        params={"limit": 500},
        headers={"X-API-Key": real["api_key"]},
    )
    assert own.status_code == 200, own.text
    assert own.json()["data"]["view"] == "merchant"
    assert "pay_real_seed" in _payment_ids(own.json())


def test_the_anonymous_view_never_returns_another_merchants_rows():
    first = _register("Sandbox One")
    second = _register("Sandbox Two")
    _record(first["merchant_id"], "pay_sandbox_one", delivery_kind="TEST")
    _record(second["merchant_id"], "pay_sandbox_two", delivery_kind="TEST")

    anonymous = client.get("/api/v1/audit/events", params={"limit": 500})
    ids = _payment_ids(anonymous.json())
    assert "pay_sandbox_one" in ids and "pay_sandbox_two" in ids

    # Naming a merchant does not widen an anonymous caller to that merchant's
    # rows: the sandbox view is the same set, whatever name is passed.
    named = client.get(
        "/api/v1/audit/events",
        params={"limit": 500, "merchant_id": second["merchant_id"]},
    )
    assert named.status_code == 200
    assert set(_payment_ids(named.json())) == set(ids)


def test_the_signed_merkle_root_of_the_anonymous_view_is_the_sandbox():
    real = _register("Root Sandbox")
    merchant_registry.set_test_flag(real["merchant_id"], False)
    _record(real["merchant_id"], "pay_root_real")

    anonymous = client.get("/api/v1/audit/merkle-root/signed")
    assert anonymous.status_code == 200, anonymous.text
    assert "pay_root_real" not in anonymous.text
