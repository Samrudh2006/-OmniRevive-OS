"""The audit ledger is merchant-scoped: no credential, no rows.

Found live on 28 Dec 2026: `GET /api/v1/audit/events` answered with no header at
all and returned every merchant's rows, so one merchant's payment ids, amounts
and failure classes could be read from outside by anyone. These tests pin the
boundary: unauthenticated is refused, a merchant key reads its own rows only,
and the operator key keeps the deployment-wide view.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app.audit_store import CryptographicAuditLedger
from backend.app.config import settings
from backend.app.main import app
from backend.app.routes import copilot

client = TestClient(app)


def _record(merchant_id: str, payment_id: str) -> None:
    from backend.app.audit_store import audit_store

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


def _register(name: str) -> dict:
    res = client.post(
        "/api/v1/merchants/register",
        json={"name": name, "email": f"{name.lower().replace(' ', '-')}@example.com"},
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


def test_an_unauthenticated_read_gets_the_sandbox_and_never_the_deployment_view():
    """No key means sandbox rows only, not the deployment view and not a 401.

    The page's console reads this endpoint with no key, so refusing it outright
    took a working panel off the URL; serving every row was the cross-tenant
    read. tests/test_audit_sandbox_view.py pins the boundary with a seeded real
    merchant's row.
    """
    assert settings.SAFE_DEMO_MODE is True
    res = client.get("/api/v1/audit/events")
    assert res.status_code == 200, res.text
    body = res.json()["data"]
    assert body["view"] == "sandbox"
    assert all(
        e["merchant_id"] in (None, "system") or (e["decision"] or {}).get("delivery_kind") == "TEST"
        for e in body["events"]
    )


def test_a_merchant_key_reads_its_own_rows_and_no_others():
    mine = _register("Alpha Scope")
    theirs = _register("Beta Scope")
    _record(mine["merchant_id"], "pay_scope_alpha")
    _record(theirs["merchant_id"], "pay_scope_beta")

    res = client.get("/api/v1/audit/events", params={"limit": 100}, headers={"X-API-Key": mine["api_key"]})
    assert res.status_code == 200, res.text
    events = res.json()["data"]["events"]
    assert events, "a merchant must be able to read its own row"
    assert all(e["merchant_id"] == mine["merchant_id"] for e in events)
    assert not any(e["payment_id"] == "pay_scope_beta" for e in events)


def test_a_merchant_key_cannot_name_another_merchant():
    mine = _register("Gamma Scope")
    theirs = _register("Delta Scope")
    res = client.get(
        "/api/v1/audit/events",
        params={"merchant_id": theirs["merchant_id"]},
        headers={"X-API-Key": mine["api_key"]},
    )
    assert res.status_code == 403, res.text


def test_the_operator_key_keeps_the_deployment_wide_view():
    mine = _register("Epsilon Scope")
    _record(mine["merchant_id"], "pay_scope_epsilon")
    res = client.get("/api/v1/audit/events", params={"limit": 100}, headers={"X-API-Key": settings.API_AUTH_KEY})
    assert res.status_code == 200, res.text
    merchants = {e["merchant_id"] for e in res.json()["data"]["events"]}
    assert mine["merchant_id"] in merchants
    assert len(merchants) > 1, "the operator view is the whole deployment"


def test_an_unknown_key_is_refused_rather_than_read_as_anonymous():
    res = client.get("/api/v1/audit/events", headers={"X-API-Key": "omk_not_a_real_key"})
    assert res.status_code == 403


def test_the_copilot_answers_an_anonymous_question_from_the_sandbox_only(monkeypatch):
    """The copilot reads the sandbox for a caller with no key, never a merchant's row."""
    monkeypatch.setattr(copilot.local_ai_breaker, "allow", lambda: False)
    _record("merch_scope_copilot", "pay_scope_copilot")
    res = client.post("/api/v1/copilot/chat", json={"query": "why did pay_scope_copilot fail?"})
    assert res.status_code == 200, res.text
    response = res.json()["data"]["response"]
    assert "No record for pay_scope_copilot in the ledger" in response, (
        "an anonymous caller must not be answered from a merchant's row; the row is not in the sandbox view"
    )


def test_verify_says_the_chain_begins_at_this_process(tmp_path):
    ledger = CryptographicAuditLedger(db_path=str(tmp_path / "boot_chain.db"))
    ledger.record_event(
        trace_id="tr_boot",
        merchant_id="system",
        payment_id="instance_boot",
        event_type="deployment.boot",
        failure_class="NONE",
        decision={"instance_started_at": 1798443235.16},
        policy_verdict="INFO",
        action_taken="BOOT",
        gateway_result={"status": "started"},
    )
    ledger.record_event(
        trace_id="tr_after",
        merchant_id="merch_after",
        payment_id="pay_after",
        event_type="test.event",
        failure_class="TEST",
        decision={"probe": True},
        policy_verdict="ALLOWED",
        action_taken="TEST_SCOPE",
    )

    result = ledger.verify_chain_integrity()
    assert result["valid"] is True
    assert result["history"]["begins_at_current_process_start"] is True
    assert isinstance(result["history"]["starts_at_epoch"], float)
    assert result["history"]["first_event_type"] == "deployment.boot"
    assert result["history"]["process_starts_recorded"] == 1
    assert "records written before that time are not in this database" in result["message"]
    assert not result["message"].startswith("Successfully verified"), (
        "a chain that starts at this process's boot must not be reported as if the whole history were verified"
    )


def test_verify_names_how_far_back_a_persisted_chain_reaches(tmp_path):
    ledger = CryptographicAuditLedger(db_path=str(tmp_path / "two_boots.db"))
    for started in (1798400000.0, 1798443235.16):
        ledger.record_event(
            trace_id="tr_boot",
            merchant_id="system",
            payment_id="instance_boot",
            event_type="deployment.boot",
            failure_class="NONE",
            decision={"instance_started_at": started},
            policy_verdict="INFO",
            action_taken="BOOT",
            gateway_result={"status": "started"},
        )

    result = ledger.verify_chain_integrity()
    assert result["valid"] is True
    assert result["history"]["begins_at_current_process_start"] is False
    assert result["history"]["process_starts_recorded"] == 2
    assert "across 2 recorded process starts" in result["message"]


def test_a_record_id_with_underscores_reaches_the_ledger(monkeypatch):
    """The ids this product writes carry underscores (pay_pagewalk_001).

    The id pattern used to stop at the first underscore, so a question about a
    real payment id was answered from the keyword table while the ledger held
    the record. This pins the id shape the product actually issues.
    """
    from backend.app.routes import copilot as copilot_module

    monkeypatch.setattr(copilot_module.local_ai_breaker, "allow", lambda: False)
    _record("merch_scope_underscore", "pay_scope_underscore_001")
    res = client.post(
        "/api/v1/copilot/chat",
        json={"query": "why did pay_scope_underscore_001 fail?"},
        headers={"X-API-Key": settings.API_AUTH_KEY},
    )
    assert res.status_code == 200, res.text
    body = res.json()["data"]
    assert body["source"] == "audit_ledger"
    assert "pay_scope_underscore_001" in body["response"]
