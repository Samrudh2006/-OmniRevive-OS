"""The README states how many tests the suite has. That number is written from
frontend/data/suite-size.json by scripts/sync_readme_suite_size.py, so a README that
disagrees with the artifact is stale documentation a reader would trust.
"""
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = REPO_ROOT / "frontend" / "data" / "suite-size.json"
README = REPO_ROOT / "README.md"

STATED = (
    re.compile(r"Pytest-(\d+)%20Tests%20Passing"),
    re.compile(r"# (\d+) tests collected, 100% passing"),
    re.compile(r"### 3\. Run the Pytest Suite \((\d+) tests\)"),
    re.compile(r"# (\d+) automated tests \(100% passing\)"),
)


def test_readme_states_the_collected_suite_size():
    expected = json.loads(ARTIFACT.read_text(encoding="utf-8"))["tests"]
    text = README.read_text(encoding="utf-8")
    for pattern in STATED:
        match = pattern.search(text)
        assert match, f"README no longer states the suite size in the form {pattern.pattern!r}"
        assert int(match.group(1)) == expected, (
            f"README says {match.group(1)} tests, frontend/data/suite-size.json says {expected}. "
            "Run python scripts/collect_suite_size.py then python scripts/sync_readme_suite_size.py."
        )
