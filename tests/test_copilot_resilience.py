from fastapi.testclient import TestClient
from backend.app.config import settings
from backend.app.main import app
from backend.app.routes import copilot

client = TestClient(app)

# The ledger branch answers only a caller that presents a credential: the rows
# belong to a merchant. These tests are about the answers, not the gate.
AUTH = {"X-API-Key": settings.API_AUTH_KEY}


def test_query_length_bounded():
    r = client.post("/api/v1/copilot/chat", json={"query": "a" * 2001})
    assert r.status_code == 422


def test_breaker_opens_after_failures_and_fallback_still_answers():
    copilot.local_ai_breaker.record_success()
    for _ in range(2):
        r = client.post("/api/v1/copilot/chat", json={"query": "what is the CAS mutex"})
        assert r.status_code == 200 and r.json()["success"] is True
    assert copilot.local_ai_breaker.state == "open"
    r = client.post("/api/v1/copilot/chat", json={"query": "what is the CAS mutex"})
    assert r.status_code == 200
    copilot.local_ai_breaker.record_success()


def _stub_ledger(monkeypatch, events, verification):
    from backend.app.audit_store import audit_store

    monkeypatch.setattr(
        audit_store,
        "get_events",
        lambda limit=50, merchant_id=None, sandbox_only=False: events,
    )
    monkeypatch.setattr(audit_store, "verify_chain_integrity", lambda: verification)
    # Skip the local-LLM probe entirely; these tests are about the ledger branch.
    monkeypatch.setattr(copilot.local_ai_breaker, "allow", lambda: False)


_BLOCK = {
    "sequence_id": 1,
    "event_id": "evt_test0001",
    "payment_id": "pay_9A12BC34DE",
    "trace_id": "tr_test0001",
    "timestamp": 1765000000.0,
    "failure_class": "TRANSIENT_GATEWAY",
    "policy_verdict": "ALLOWED",
    "action_taken": "SCHEDULE_MANDATE_RETRY",
    "decision": {"raw_error_code": "GATEWAY_ERROR"},
    "current_hash": "a" * 64,
    "prev_hash": "0" * 64,
}


def test_payment_id_question_answers_from_the_ledger(monkeypatch):
    _stub_ledger(monkeypatch, [_BLOCK], {"valid": True, "total_events": 1, "latest_head_hash": "a" * 64})
    r = client.post("/api/v1/copilot/chat", json={"query": "why did pay_9A12BC34DE fail?"}, headers=AUTH)
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["source"] == "audit_ledger"
    assert "pay_9A12BC34DE" in body["response"]
    assert "TRANSIENT_GATEWAY" in body["response"]
    # the keyword table's generic blurb must not answer a record question
    assert "Top 0.1%" not in body["response"]


def test_unknown_id_gets_its_own_state_not_another_payment(monkeypatch):
    _stub_ledger(monkeypatch, [_BLOCK], {"valid": True, "total_events": 1, "latest_head_hash": "a" * 64})
    r = client.post("/api/v1/copilot/chat", json={"query": "why did pay_DOESNOTEXIST1 fail?"}, headers=AUTH)
    body = r.json()["data"]
    assert body["source"] == "audit_ledger"
    assert "No record for pay_DOESNOTEXIST1 in the ledger" in body["response"]
    assert "pay_9A12BC34DE" not in body["response"]


def test_chain_question_is_honest_about_a_single_block(monkeypatch):
    _stub_ledger(monkeypatch, [_BLOCK], {"valid": True, "total_events": 1, "latest_head_hash": "a" * 64})
    r = client.post("/api/v1/copilot/chat", json={"query": "is the ledger chain valid?"}, headers=AUTH)
    body = r.json()["data"]
    assert body["source"] == "audit_ledger"
    assert "it only holds one block" in body["response"]


def test_empty_ledger_says_so(monkeypatch):
    _stub_ledger(monkeypatch, [], {"valid": True, "total_events": 0, "latest_head_hash": ""})
    r = client.post("/api/v1/copilot/chat", json={"query": "what is the last failure?"}, headers=AUTH)
    body = r.json()["data"]
    assert "No failure is recorded yet" in body["response"]


def test_conceptual_question_keeps_its_answer(monkeypatch):
    _stub_ledger(monkeypatch, [_BLOCK], {"valid": True, "total_events": 1, "latest_head_hash": "a" * 64})
    r = client.post("/api/v1/copilot/chat", json={"query": "what is the CAS mutex"})
    body = r.json()["data"]
    assert body["source"] == "omni_neural_index"
