#!/usr/bin/env python3
"""Write the size of the pytest suite into the README from frontend/data/suite-size.json.

The README quotes the suite size in four places. Typed numbers go stale, so they are
written from the same artifact the landing page publishes. tests/test_readme_suite_size.py
fails when the README and the artifact disagree.

Usage: python scripts/collect_suite_size.py && python scripts/sync_readme_suite_size.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = REPO_ROOT / "frontend" / "data" / "suite-size.json"
README = REPO_ROOT / "README.md"

# Each pattern keeps its surrounding words and replaces only the number.
PATTERNS = (
    (re.compile(r"Pytest-\d+%20Tests%20Passing"), "Pytest-{n}%20Tests%20Passing"),
    (re.compile(r"# \d+ tests collected, 100% passing"), "# {n} tests collected, 100% passing"),
    (re.compile(r"### 3\. Run the Pytest Suite \(\d+ tests\)"), "### 3. Run the Pytest Suite ({n} tests)"),
    (re.compile(r"# \d+ automated tests \(100% passing\)"), "# {n} automated tests (100% passing)"),
)


def main() -> int:
    count = json.loads(ARTIFACT.read_text(encoding="utf-8"))["tests"]
    text = README.read_text(encoding="utf-8")
    changed = 0
    for pattern, template in PATTERNS:
        replacement = template.format(n=count)
        text, hits = pattern.subn(replacement, text)
        if hits == 0:
            print(f"no match for {pattern.pattern!r}", file=sys.stderr)
            return 1
        changed += hits
    README.write_text(text, encoding="utf-8")
    print(f"README now states {count} tests in {changed} places")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
