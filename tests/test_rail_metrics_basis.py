"""The rail figures a visitor sees must say what they rest on.

Two things were found on the live host on 28 Dec 2026:

1. /api/v1/gateways/rails returned "45,000 TPS", "0.18ms" and "99.999%" for
   rails this deployment has never carried a payment on, with nothing marking
   them modeled. They are design targets from each rail's published spec, so the
   response now says so per rail and the card template prints the basis.

2. The feature-detail modal (the visitor-facing rail panel) printed
   "8 Active" and the rail names. "Active" only meant "in the list"; it read as
   "wired up and able to take a payment", which no rail here can do.

Note: frontend/js/app-inline-3.js also carries a rail card grid with the same
basis caption, but its modal (#multi-rail-modal) does not exist in the page, so
that grid never renders. The assertions below target the panel that does.
"""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)

ROOT = Path(__file__).resolve().parents[1]
MODAL = ROOT / "frontend" / "components" / "featureDetailModal.js"


def test_every_rail_carries_the_basis_of_its_numbers():
    res = client.get("/api/v1/gateways/rails")
    assert res.status_code == 200
    data = res.json()["data"]

    assert data["metrics_basis"] == "modeled_design_target"
    assert data["rails"], "no rails returned"
    for rail in data["rails"]:
        assert rail.get("metrics_basis") == "modeled_design_target", rail["id"]
        # The numbers themselves stay; only their basis is now stated.
        assert rail["metrics"]["throughput"]
    # The modal needs this field to say what a rail can actually do.
    assert "configured_rails" in data


def test_the_rail_panel_says_what_active_and_credentialed_mean():
    source = MODAL.read_text(encoding="utf-8")
    # The old wording claimed every listed rail was active.
    assert 'count + " Active"' not in source
    assert 'count + " Supported"' in source
    assert "configured_rails" in source
    assert "none credentialed here, simulation only" in source
