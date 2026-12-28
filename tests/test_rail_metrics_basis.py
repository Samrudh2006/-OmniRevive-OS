"""The rail cards print TPS, latency and SLA figures for rails this deployment
has never carried a payment on. Those numbers are design targets from each
rail's published spec, so the API says so and the page prints the basis next to
the numbers. Found on the live host 28 Dec 2026: /api/v1/gateways/rails returned
"45,000 TPS", "0.18ms" and "99.999%" with nothing marking them modeled, under a
heading that called them live.
"""
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)

PAGE_MODULE = Path(__file__).resolve().parents[1] / "frontend" / "js" / "app-inline-3.js"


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


def test_the_page_prints_the_basis_and_the_credential_state():
    source = PAGE_MODULE.read_text(encoding="utf-8")
    # The sentence a reader sees above the numbers.
    assert "Modeled design targets" in source
    assert "not measured on this deployment" in source
    # The per-card credential state, derived from configured_rails.
    assert "configuredRails.includes(rail.id)" in source
    assert "simulation only" in source
    # The old heading called modeled numbers live.
    assert "Live Engineering Metrics Grid" not in source
