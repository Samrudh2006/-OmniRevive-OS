"""Switching the active rail changes where every recovery is routed.

Found live on 28 Dec 2026: POST /api/v1/gateways/select answered 200 to a caller
holding nothing but the browser demo session, and switched the deployment to the
Juspay adapter. SAFE_DEMO_MODE is not a credential for a deployment-wide change,
so the route now refuses a caller that presents no key, and the rails metadata no
longer calls a rail configured unless it can reach a provider and move money.
"""

from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.gateways import multi_rail_router
from backend.app.main import app

client = TestClient(app)


def test_switching_the_rail_without_a_credential_is_refused():
    assert settings.SAFE_DEMO_MODE is True
    before = multi_rail_router.active_rail
    res = client.post("/api/v1/gateways/select", json={"rail_id": "juspay"})
    assert res.status_code == 401, res.text
    assert multi_rail_router.active_rail == before, "a refused call must not move the rail"


def test_the_operator_key_can_switch_and_restore():
    before = multi_rail_router.active_rail
    try:
        res = client.post(
            "/api/v1/gateways/select",
            json={"rail_id": "juspay"},
            headers={"X-API-Key": settings.API_AUTH_KEY},
        )
        assert res.status_code == 200, res.text
        assert res.json()["active_rail"] == "juspay"
    finally:
        client.post(
            "/api/v1/gateways/select",
            json={"rail_id": before},
            headers={"X-API-Key": settings.API_AUTH_KEY},
        )


def test_a_rail_that_cannot_move_money_is_not_listed_as_configured():
    meta = multi_rail_router.get_supported_rails_meta()
    for rail_id in meta["configured_rails"]:
        adapter = multi_rail_router.adapters[rail_id]
        assert getattr(adapter, "moves_money", False) and adapter.is_configured(), (
            f"{rail_id} is listed as configured but cannot reach a provider"
        )
    assert set(meta["configured_rails"]) | set(meta["heuristic_rails"]) == set(meta["active_rails"])
