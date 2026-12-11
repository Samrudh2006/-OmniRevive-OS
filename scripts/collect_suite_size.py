#!/usr/bin/env python3
"""Collect the size of the pytest suite and write it to frontend/data/suite-size.json.

The landing page publishes this number, so it is generated from the repository rather
than typed into the page. tests/test_landing_suite_size.py re-collects the suite on
every run and fails when this file is stale, which keeps the published figure honest.

Usage: python scripts/collect_suite_size.py
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = REPO_ROOT / "frontend" / "data" / "suite-size.json"
COMMAND = [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"]


def collect_count() -> int:
    result = subprocess.run(COMMAND, cwd=REPO_ROOT, capture_output=True, text=True, timeout=180)
    match = re.search(r"(\d+) tests? collected", result.stdout)
    if not match:
        raise SystemExit(f"could not read a collected test count from pytest output:\n{result.stdout[-2000:]}")
    return int(match.group(1))


def main() -> None:
    count = collect_count()
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "tests": count,
        "command": "pytest --collect-only -q tests",
        "collected_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "note": "Collected from tests/ in this repository. The suite runs in the repo; no coverage figure is published.",
    }
    ARTIFACT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {ARTIFACT.relative_to(REPO_ROOT)} with {count} tests")


if __name__ == "__main__":
    main()
