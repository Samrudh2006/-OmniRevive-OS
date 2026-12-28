"""Tier-1 route gate: dispatch, approve and money-adjacent writes need a session.

The general suite runs with REQUIRE_DEMO_SESSION switched off (see conftest).
These tests switch it on and pin both halves of the contract: a browser demo
session or an API key gets through, nothing else does, and the routes a demo
needs stay open so the panel never looks gated when it is not.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.app.services import demo_session

GATED_POSTS = (
    ("/api/v1/cfo/approve", {}),
    ("/api/v1/cfo/reject", {}),
    ("/api/v1/cfo/sign-approval", {}),
    ("/api/v1/cfo/quorum-lock", {}),
    ("/api/v1/communication/email/send", {}),
    ("/api/v1/system/rebalance-traffic", {}),
    ("/api/v1/telemetry/npci-switch/update", {}),
    ("/api/v1/b2b/whatsapp-flow", {}),
    ("/api/v1/invoices/inv_gate_1/mutate", {}),
    ("/api/v1/gateways/select", {}),
    ("/api/v1/cloudflare/backup-to-r2", {}),
    ("/agency/run_cycle", {}),
    ("/agency/send_daily_report?email=ops@example.com", {}),
)

OPEN_POSTS = (
    ("/api/v1/simulate/failure", {}),
    ("/api/v1/benchmark/run", {}),
    ("/api/v1/eval/run-suite", {}),
    ("/api/v1/b2b/voice/turn", {"customer_speech_text": "Invoice check karo"}),
)


@pytest.fixture()
def gate_on(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_DEMO_SESSION", True, raising=False)
    yield


def _client_with_session() -> TestClient:
    client = TestClient(app)
    client.cookies.set(demo_session.COOKIE_NAME, demo_session.issue())
    return client


@pytest.mark.parametrize("path,payload", GATED_POSTS)
def test_gated_route_refuses_a_client_without_a_session(gate_on, path, payload):
    response = TestClient(app).post(path, json=payload)
    assert response.status_code == 401, path
    body = response.json()
    # The demo UI reads these two fields, so they sit at the top level.
    assert body["error"] == "AUTH_REQUIRED"
    assert isinstance(body["message"], str) and body["message"]
    assert body["success"] is False


@pytest.mark.parametrize("path,payload", GATED_POSTS)
def test_gated_route_lets_a_browser_session_through(gate_on, path, payload):
    response = _client_with_session().post(path, json=payload)
    # A route may still refuse on its own role check; what must never happen is
    # the gate rejecting a browser that already holds a session.
    if response.status_code == 401:
        assert response.json().get("error") != "AUTH_REQUIRED", path


def test_gated_route_accepts_an_api_key(gate_on, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", "k" * 32)
    response = TestClient(app).post("/api/v1/cfo/approve", json={}, headers={"X-API-Key": "k" * 32})
    assert response.status_code != 401


def test_gated_route_rejects_a_wrong_api_key(gate_on, monkeypatch):
    monkeypatch.setenv("API_AUTH_KEY", "k" * 32)
    response = TestClient(app).post("/api/v1/cfo/approve", json={}, headers={"X-API-Key": "wrong"})
    assert response.status_code == 401


def test_flag_switches_the_gate_off(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_DEMO_SESSION", False, raising=False)
    response = TestClient(app).post("/api/v1/cfo/approve", json={})
    assert response.status_code != 401


@pytest.mark.parametrize("path,payload", OPEN_POSTS)
def test_routes_the_demo_needs_stay_open(gate_on, path, payload):
    response = TestClient(app).post(path, json=payload)
    assert response.status_code != 401, path


def test_panel_reads_stay_open(gate_on):
    client = TestClient(app)
    for path in ("/api/v1/dashboard/summary", "/api/v1/telemetry/npci-switch"):
        assert client.get(path).status_code == 200, path


def test_the_ledger_is_not_one_of_the_open_panel_reads(gate_on):
    """The ledger holds merchants' payment ids and amounts, so the deployment
    view is not open. An anonymous caller reads the sandbox and nothing else.

    It used to sit in the list above, which is why an anonymous GET returned
    every tenant's rows. Aggregate panels stay open; records do not.
    """
    client = TestClient(app)
    response = client.get("/api/v1/audit/events")
    assert response.status_code == 200
    body = response.json()["data"]
    assert body["view"] == "sandbox"
    assert all(
        e["merchant_id"] in (None, "system") or (e["decision"] or {}).get("delivery_kind") == "TEST"
        for e in body["events"]
    )


def test_session_endpoint_error_is_flat_for_visitors():
    response = TestClient(app).get("/api/v1/session/demo")
    assert response.status_code == 403
    body = response.json()
    assert body["error"] == "BROWSER_SESSION_ONLY"
    assert "browser" in body["message"].lower()
