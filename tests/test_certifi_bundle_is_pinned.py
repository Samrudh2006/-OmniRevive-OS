"""The CA bundle every outbound request verifies against must be pinned above
the version that carries the revoked emSign ECC Root CA - G3 (GHSA-6q48-6c7w-9gw2,
CVE-2026-144304). Found 28 Dec 2026: requirements.txt left certifi to resolution
and the resolved 2026.07.22 shipped that root on the outbound TLS path.
"""
import re
from pathlib import Path

REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"
FIXED = (2026, 10, 19)  # 2026.10.19 restored the unaffected emSign roots, G3 stays out


def _pin():
    text = REQUIREMENTS.read_text(encoding="utf-8")
    match = re.search(r"^certifi==([0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2})\s*$", text, re.M)
    return match.group(1) if match else None


def test_certifi_is_pinned_at_or_above_the_fix():
    pinned = _pin()
    assert pinned, "certifi is not pinned in requirements.txt"
    assert tuple(int(p) for p in pinned.split(".")) >= FIXED, f"certifi pinned at {pinned}, below 2026.10.19"


def test_the_resolved_bundle_does_not_carry_the_revoked_root():
    certifi = __import__("certifi")
    bundle = Path(certifi.where()).read_text(encoding="utf-8", errors="replace")
    assert "emSign ECC Root CA - G3" not in bundle


def test_health_reports_the_bundle_the_running_build_uses():
    """The pin is only checkable on the deployment if the build says which
    bundle it is verifying against, so /health carries it."""
    from fastapi.testclient import TestClient

    from backend.app.main import app

    res = TestClient(app).get("/api/v1/health")
    assert res.status_code == 200
    reported = res.json()["data"].get("certificate_bundle")
    assert reported, "health does not report the certificate bundle"
    assert reported != "unavailable"
    assert tuple(int(p) for p in reported.split(".")) >= FIXED
