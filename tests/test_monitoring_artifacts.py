"""The Grafana dashboard and the app's metrics endpoint must agree."""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app

DASHBOARD = Path("monitoring/grafana/dashboards/omnirevive-os.json")
MONITORS = Path("monitoring/uptime-kuma/monitors.json")
COMPOSE = Path("monitoring/docker-compose.yml")


def _dashboard_metrics():
    dashboard = json.loads(DASHBOARD.read_text())
    exprs = [t["expr"] for p in dashboard["panels"] for t in p["targets"]]
    names = set()
    for expr in exprs:
        names.update(re.findall(r"omnirevive_[a-z0-9_]+", expr))
    return dashboard, exprs, names


def test_dashboard_labels_exist_on_the_exported_metrics():
    _dashboard, _exprs, _names = _dashboard_metrics()
    dashboard = json.loads(DASHBOARD.read_text())
    labels_used = set()
    for panel in dashboard["panels"]:
        for target in panel["targets"]:
            labels_used.update(re.findall(r"by \(([a-z_, ]+)\)", target["expr"]))
            labels_used.update(re.findall(r"\{\{([a-z_]+)\}\}", target["expr"]))
    used = {label.strip() for group in labels_used for label in group.split(",")}
    client = TestClient(app)
    client.get("/health")
    exposed = client.get("/metrics").text
    exported_labels = set(re.findall(r'([a-z_]+)="', exposed))
    missing = sorted(used - exported_labels)
    assert missing == [], f"dashboard groups by labels the app never sets: {missing}"


def test_dashboard_only_queries_metrics_the_app_exports():
    _dashboard, exprs, names = _dashboard_metrics()
    assert exprs, "dashboard has no queries"
    client = TestClient(app)
    client.get("/health")  # one real request so the duration histogram has an observation
    exposed = client.get("/metrics").text
    missing = sorted(n for n in names if n not in exposed)
    assert missing == [], f"dashboard queries metrics the app does not export: {missing}"


def test_metrics_endpoint_is_prometheus_text():
    response = TestClient(app).get("/metrics")
    assert response.status_code == 200
    body = response.text
    assert "# TYPE omnirevive_http_requests_total" in body
    assert "omnirevive_diagnostic_latency_seconds_bucket" in body


def test_uptime_kuma_monitors_point_at_the_live_host_and_one_is_inverted():
    monitors = json.loads(MONITORS.read_text())["monitors"]
    assert monitors
    for monitor in monitors:
        assert monitor["url"].startswith("https://omnirevive-os.onrender.com"), monitor["url"]
    readiness = next(m for m in monitors if m["name"] == "Readiness")
    assert readiness["url"].endswith("/health/ready")
    assert not any(m["url"].endswith("/metrics") for m in monitors)
    cfo = next(m for m in monitors if "cfo/queue" in m["url"])
    assert cfo["accepted_statuscodes"] == ["401"]
    readme = Path("monitoring/README.md").read_text()
    assert "`/metrics` stays closed with 403 until `METRICS_TOKEN` is set on the host" in readme


def test_compose_stack_is_self_hosted_only():
    text = COMPOSE.read_text()
    for image in ("prom/prometheus:", "grafana/grafana-oss:", "louislam/uptime-kuma:"):
        assert image in text, image
    lowered = text.lower()
    for paid in ("datadog", "newrelic", "sentry.io", "grafana-cloud", "api_key"):
        assert paid not in lowered, paid


def test_static_assets_carry_a_cache_policy():
    client = TestClient(app)
    # The app entry (main.js) is deliberately served no-cache so a deploy is
    # picked up immediately; the versioned stylesheets are safe to cache.
    for path in ("/static/styles/main.css?v=3.3", "/static/styles/tailwind.css?v=1"):
        response = client.get(path)
        assert response.status_code == 200, path
        cache = response.headers.get("cache-control", "")
        assert "max-age=" in cache, (path, cache)
    entry = client.get("/static/main.js")
    assert entry.status_code == 200
    assert "no-cache" in entry.headers.get("cache-control", "")
    # The HTML is left uncached on purpose so a deploy is picked up at once.


def test_hero_image_is_preloaded_for_lcp():
    html = (__import__("pathlib").Path("frontend/index.html")).read_text()
    assert 'rel="preload" as="image" href="/assets/hero_fintech_india_day.webp' in html
    assert 'fetchpriority="high"' in html
    # The image the preload names must be the one the hero actually paints.
    css = (__import__("pathlib").Path("frontend/styles/main.css")).read_text()
    assert "hero_fintech_india_day.webp" in css
