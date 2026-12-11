"""Tests for the demo-session token, its endpoint, and the gated-route dependency.

Nothing in the app depends on ``require_demo_session`` yet, so these tests mount
a probe route on their own app to exercise the dependency without changing the
behaviour of any real endpoint.
"""

import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import demo_session


def _client() -> TestClient:
    return TestClient(app)


def _error_detail(response):
    """Gate errors are flat at the top level; other HTTPException details stay nested."""
    body = response.json()
    if isinstance(body.get("error"), str):
        return body
    if isinstance(body.get("detail"), dict):
        return body["detail"]
    nested = body.get("error", {})
    return nested.get("message") if isinstance(nested, dict) else body


def test_issued_token_verifies_and_carries_expiry():
    token = demo_session.issue(now=1_000_000)
    payload = demo_session.verify(token, now=1_000_000)
    assert payload is not None
    assert payload["v"] == 1
    assert payload["exp"] > payload["iat"]
    assert len(payload["nonce"]) == 16


def test_expired_token_is_rejected():
    token = demo_session.issue(now=1_000_000, ttl_seconds=60)
    assert demo_session.verify(token, now=1_000_030) is not None
    assert demo_session.verify(token, now=1_000_060) is None


def test_tampered_token_is_rejected():
    token = demo_session.issue()
    segment, signature = token.split(".", 1)
    flipped = ("A" if segment[0] != "A" else "B") + segment[1:]
    assert demo_session.verify(f"{flipped}.{signature}") is None
    flipped_sig = signature[:-1] + ("A" if signature[-1] != "A" else "B")
    assert demo_session.verify(f"{segment}.{flipped_sig}") is None
    assert demo_session.verify("not-a-token") is None
    assert demo_session.verify(None) is None


def test_secret_from_environment_changes_signature(monkeypatch):
    token = demo_session.issue()
    assert demo_session.verify(token) is not None
    monkeypatch.setenv("DEMO_SESSION_SECRET", "another-secret")
    assert demo_session.verify(token) is None


def test_session_endpoint_sets_cookie_for_browser_navigation():
    response = _client().get("/api/v1/session/demo", headers={"Sec-Fetch-Site": "same-origin"})
    assert response.status_code == 200
    body = response.json()
    assert body["actor"] == demo_session.ACTOR_DEMO_SESSION
    assert body["expires_in"] == demo_session.SESSION_TTL_SECONDS
    cookie = response.cookies.get(demo_session.COOKIE_NAME)
    assert cookie and demo_session.verify(cookie) is not None
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/" in header


def test_session_endpoint_refuses_scripted_clients():
    # curl and other scripts send no Sec-Fetch-Site.
    response = _client().get("/api/v1/session/demo")
    assert response.status_code == 403
    assert _error_detail(response)["error"] == "BROWSER_SESSION_ONLY"
    assert demo_session.COOKIE_NAME not in response.cookies


def test_gated_dependency_rejects_without_credentials(monkeypatch):
    from backend.app.config import settings

    monkeypatch.setattr(settings, "REQUIRE_DEMO_SESSION", True, raising=False)
    probe = FastAPI()

    @probe.get("/probe")
    async def _probe(actor: str = __import__("fastapi").Depends(demo_session.require_demo_session)):
        return {"actor": actor}

    response = TestClient(probe).get("/probe")
    assert response.status_code == 401
    assert _error_detail(response)["error"] == "AUTH_REQUIRED"


def test_gated_dependency_accepts_session_cookie_and_api_key(monkeypatch):
    from fastapi import Depends
    from backend.app.config import settings

    monkeypatch.setattr(settings, "REQUIRE_DEMO_SESSION", True, raising=False)

    probe = FastAPI()

    @probe.get("/probe")
    async def _probe(actor: str = Depends(demo_session.require_demo_session)):
        return {"actor": actor}

    client = TestClient(probe)
    client.cookies.set(demo_session.COOKIE_NAME, demo_session.issue())
    assert client.get("/probe").json() == {"actor": demo_session.ACTOR_DEMO_SESSION}

    client.cookies.clear()
    monkeypatch.setenv("API_AUTH_KEY", "k" * 32)
    assert client.get("/probe", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/probe", headers={"X-API-Key": "k" * 32}).json() == {
        "actor": demo_session.ACTOR_API_KEY
    }
    assert client.get("/probe", headers={"Authorization": "Bearer " + "k" * 32}).status_code == 200


def test_openapi_documents_the_session_endpoint_without_requiring_auth():
    schema = _client().get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/session/demo"]["get"]
    assert operation["summary"] == "Issue A Browser Demo Session"
    assert operation.get("security") == []
    schemes = schema.get("components", {}).get("securitySchemes", {})
    assert set(schemes) >= {"ApiKeyAuth", "MetricsToken"}
    assert "/api/v1/session/demo" not in {
        path
        for path, methods in schema["paths"].items()
        for method, op in methods.items()
        if op.get("security")
    }
