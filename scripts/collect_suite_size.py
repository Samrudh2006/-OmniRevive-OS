#!/usr/bin/env python3
"""Collect the size of the pytest suite, and the last run's outcome, into
frontend/data/suite-size.json.

The landing page publishes this number, so it is generated from the repository
rather than typed into the page. `tests/test_landing_suite_size.py` re-collects
the suite on every run and fails when the collected count and this file
disagree, which keeps the published figure honest.

The file also carries the last run's counts, so the page can show what the suite
did and not only how many tests exist. `--run` performs that run; `--from-report`
records one that was already performed (for example the chunked run used when
the whole suite does not fit in one command), naming how it was produced.

Usage:
  python scripts/collect_suite_size.py                 # collected count only
  python scripts/collect_suite_size.py --run           # run the suite, record both
  python scripts/collect_suite_size.py --from-report /tmp/suite_summary.txt \
      --method "chunked, 23 chunks of 5 files"
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACT = REPO_ROOT / "frontend" / "data" / "suite-size.json"
COLLECT_COMMAND = [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"]
RUN_COMMAND = [sys.executable, "-m", "pytest", "-q", "-p", "no:warnings", "tests"]

SUMMARY = re.compile(r"(\d+) passed(?:, (\d+) skipped)?(?:, (\d+) failed)?")


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def collect_count() -> int:
    result = subprocess.run(COLLECT_COMMAND, cwd=REPO_ROOT, capture_output=True, text=True, timeout=180)
    match = re.search(r"(\d+) tests? collected", result.stdout)
    if not match:
        raise SystemExit(f"could not read a collected test count from pytest output:\n{result.stdout[-2000:]}")
    return int(match.group(1))


def parse_counts(text: str) -> dict:
    """Sum every pytest summary line in the text."""
    passed = skipped = failed = 0
    for line in text.splitlines():
        match = SUMMARY.search(line)
        if match and ("passed" in line or "failed" in line):
            passed += int(match.group(1) or 0)
            skipped += int(match.group(2) or 0)
            failed += int(match.group(3) or 0)
    return {"passed": passed, "skipped": skipped, "failed": failed}


def head_commit() -> str:
    result = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True)
    return result.stdout.strip() or "unknown"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true", help="run the suite and record its outcome")
    parser.add_argument("--from-report", help="a file of pytest summary lines from a run already performed")
    parser.add_argument("--method", default="single pytest run", help="how the recorded run was produced")
    args = parser.parse_args()

    count = collect_count()
    payload = {
        "tests": count,
        "command": "pytest --collect-only -q tests",
        "collected_at": _now(),
        "note": "Collected from tests/ in this repository. The suite runs in the repo; no coverage figure is published.",
    }

    run_text = None
    if args.run:
        result = subprocess.run(RUN_COMMAND, cwd=REPO_ROOT, capture_output=True, text=True)
        run_text = result.stdout[-4000:]
    elif args.from_report:
        run_text = Path(args.from_report).read_text(encoding="utf-8", errors="replace")

    if run_text is not None:
        counts = parse_counts(run_text)
        total = counts["passed"] + counts["skipped"] + counts["failed"]
        if total == 0:
            raise SystemExit("no pytest summary line found; refusing to record an empty run")
        payload["last_run"] = {
            **counts,
            "total": total,
            "ran_at": _now(),
            "commit": head_commit(),
            "method": args.method,
        }
        if counts["passed"] + counts["skipped"] != count:
            print(
                f"warning: the run accounted for {total} tests, the suite collects {count}. "
                "The page will show both figures.",
                file=sys.stderr,
            )
    elif ARTIFACT.exists():
        previous = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        if "last_run" in previous:
            payload["last_run"] = previous["last_run"]

    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    summary = f"{count} collected"
    if "last_run" in payload:
        lr = payload["last_run"]
        summary += f", last run {lr['passed']} passed / {lr['skipped']} skipped / {lr['failed']} failed"
    print(f"wrote {ARTIFACT.relative_to(REPO_ROOT)}: {summary}")


if __name__ == "__main__":
    main()
