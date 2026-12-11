"""Public-surface SEO hygiene: robots groups, sitemap dates, breadcrumbs, share card.

Each test pins a claim the deployment makes to a visitor or a crawler so it
cannot drift back to a hand-typed value.
"""

import os
import re
import time

from fastapi.testclient import TestClient

from backend.app.main import app

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")


def _client() -> TestClient:
    return TestClient(app)


def _expected_lastmod(target: str) -> str:
    """The page file's last commit date, else its mtime, resolved independently here."""
    import subprocess

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        completed = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", os.path.relpath(target, repo_root)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
        )
        value = completed.stdout.strip()
        if completed.returncode == 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
            return value
    except Exception:
        pass
    return time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(target)))


def _robots_groups(body: str):
    groups = []
    current = None
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        field, _, value = stripped.partition(":")
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            current = {"agent": value, "rules": []}
            groups.append(current)
        elif field in {"allow", "disallow"} and current is not None:
            current["rules"].append((field, value))
    return groups


def test_robots_disallow_rules_live_in_the_wildcard_group():
    body = _client().get("/robots.txt").text
    groups = _robots_groups(body)
    wildcard = [g for g in groups if g["agent"] == "*"]
    assert wildcard, "robots.txt must have a User-agent: * group"
    wildcard_rules = wildcard[0]["rules"]
    assert ("disallow", "/docs") in wildcard_rules
    assert ("disallow", "/api/v1/cfo/approve") in wildcard_rules
    assert ("disallow", "/api/v1/copilot/execute") in wildcard_rules
    for group in groups:
        if group["agent"] == "*":
            continue
        assert not [rule for rule in group["rules"] if rule[0] == "disallow"], (
            f"Disallow under User-agent: {group['agent']} only binds that crawler"
        )


def test_sitemap_lastmod_comes_from_the_page_files():
    body = _client().get("/sitemap.xml").text
    assert "2026-10-09" not in body
    blocks = re.findall(r"<url>.*?</url>", body, re.S)
    assert blocks
    dated = 0
    for block in blocks:
        loc = re.search(r"<loc>([^<]+)</loc>", block).group(1)
        path = loc.split("://", 1)[-1].split("/", 1)[1] if "/" in loc.split("://", 1)[-1] else ""
        slug = path.strip("/")
        target = (
            os.path.join(FRONTEND_DIR, "index.html")
            if not slug
            else os.path.join(FRONTEND_DIR, "pages", f"{slug}.html")
        )
        lastmod = re.search(r"<lastmod>([^<]+)</lastmod>", block)
        if not os.path.isfile(target):
            assert lastmod is None, f"{loc} has no page file but carries a lastmod"
            continue
        assert lastmod is not None, f"{loc} serves a real file but has no lastmod"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", lastmod.group(1))
        assert lastmod.group(1) == _expected_lastmod(target)
        dated += 1
    assert dated >= 13


def test_homepage_breadcrumb_does_not_place_the_homepage_deeper_in_the_site():
    html = _client().get("/").text
    import json

    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    breadcrumbs = []
    for block in blocks:
        data = json.loads(block)
        for item in data.get("@graph", [data]):
            if isinstance(item, dict) and item.get("@type") == "BreadcrumbList":
                breadcrumbs.append(item)
    assert len(breadcrumbs) == 1
    elements = breadcrumbs[0]["itemListElement"]
    assert [element["name"] for element in elements] == ["Home"]
    assert elements[0]["item"].rstrip("/") == "https://razorrevive-os.onrender.com"




def test_share_card_uses_a_page_image_not_a_vendor_logo():
    html = _client().get("/").text
    og = re.search(r'<meta property="og:image" content="([^"]+)"', html).group(1)
    twitter = re.search(r'<meta name="twitter:image" content="([^"]+)"', html).group(1)
    assert og == twitter
    assert og.endswith("/assets/hero_fintech_india_day.jpg")
    assert "logo" not in og
    assert os.path.isfile(os.path.join(FRONTEND_DIR, "assets", "hero_fintech_india_day.jpg"))
