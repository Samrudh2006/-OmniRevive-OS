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
