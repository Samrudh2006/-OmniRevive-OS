"""The landing page publishes the size of this test suite, so the published number must
match the repository. scripts/collect_suite_size.py regenerates the artifact; this test
fails when the artifact and the collected suite disagree.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = REPO_ROOT / "frontend" / "data" / "suite-size.json"


def test_suite_size_artifact_matches_collected_suite():
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert isinstance(payload.get("tests"), int) and payload["tests"] > 0
    assert payload.get("command") == "pytest --collect-only -q tests"
    assert isinstance(payload.get("collected_at"), str) and payload["collected_at"]

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    match = re.search(r"(\d+) tests? collected", result.stdout)
    assert match, f"pytest collection produced no count:\n{result.stdout[-2000:]}"
    collected = int(match.group(1))
    assert payload["tests"] == collected, (
        "frontend/data/suite-size.json is stale: it says "
        f"{payload['tests']} tests, the suite collects {collected}. "
        "Run python scripts/collect_suite_size.py."
    )


def test_the_published_number_is_a_run_not_only_a_collection():
    """The card publishes what the last full run did. If the artifact carries a
    run, its counts must reconcile with the collected count - otherwise the page
    shows a figure nothing compares with the suite."""
    payload = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    run = payload.get("last_run")
    if not run:
        return  # an artifact without a recorded run says so on the page
    assert run["passed"] + run["skipped"] + run["failed"] == run["total"]
    assert run["total"] == payload["tests"], (
        f"the recorded run covered {run['total']} tests, the suite collects {payload['tests']}"
    )
    assert isinstance(run.get("commit"), str) and run["commit"]
    assert isinstance(run.get("method"), str) and run["method"]


def test_the_page_states_the_gap_and_the_reason_on_the_landing_copy():
    """A stranger reading the product must be able to find that no gateway
    credential is configured, and why the recovery number is zero."""
    page = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "RAZORPAY_KEY_ID" in page
    assert "NO_GATEWAY_CREDENTIALS" in page
    assert "confirmed-recovery rate is zero" in page


def test_the_card_is_one_clause_and_a_link_to_the_evidence():
    """The hero card carries the number and one clause; the provenance belongs
    on /suite-evidence, which a reader can open."""
    js = (REPO_ROOT / "frontend" / "js" / "inline-index-5.js").read_text(encoding="utf-8")
    assert "/suite-evidence" in js
    assert "how this is counted" in js
    # The method description must not be back in the card.
    assert "run.method" not in js
    page = (REPO_ROOT / "frontend" / "pages" / "suite-evidence.html").read_text(encoding="utf-8")
    for field in ("last_run", "method", "commit", "ran_at", "collect_suite_size.py --run"):
        assert field in page, field
    routes = (REPO_ROOT / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert '"/suite-evidence": "suite-evidence.html"' in routes
