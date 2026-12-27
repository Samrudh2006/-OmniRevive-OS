"""The boot seed must run the held-out benchmark only when no summary exists.

A boot that re-ran every time would quietly overwrite a real measurement with a
fresh one on every deploy, and nothing on the page would look wrong. These tests
pin the two rules: run when there is nothing, do not run when there is, and
never make startup wait for it.
"""

import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.routes import benchmarks as benchmarks_route
from backend.app.services import telemetry_service


def _fake_results():
    return {
        "total_records": 100,
        "total_at_risk_gmv": 1000.0,
        "recovered_gmv": 400.0,
        "recovered_count": 50,
        "gmv_recovery_rate_pct": 40.0,
        "classification_accuracy_pct": 90.0,
        "mean_latency_ms": 1.0,
        "false_positive_overhead_inr": 10.0,
        "human_escalations": 2,
        "safety_suppressions": 0,
        "quiet_hour_deferrals": 1,
        "category_stats": {},
    }


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Point the summary file at a scratch directory and start from an empty cache."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "recovery_audit.db"))
    empty = {"is_simulated": True, "benchmark_cohort": "100_case_held_out", "run_count": 0}
    monkeypatch.setattr(telemetry_service, "LATEST_BENCHMARK_CACHE", dict(empty))
    monkeypatch.setattr(benchmarks_route, "LATEST_BENCHMARK_CACHE", dict(empty))
    yield tmp_path


def _cache_path(tmp_path):
    return os.path.join(str(tmp_path), "latest_benchmark.json")


def test_seed_runs_once_when_no_summary_exists(monkeypatch, isolated_state):
    calls = []

    def fake_run(verbose=False):
        calls.append(1)
        return _fake_results()

    monkeypatch.setattr(benchmarks_route, "run_held_out_benchmark", fake_run)

    result = asyncio.run(benchmarks_route.seed_benchmark_summary_if_missing())

    assert result["ran"] is True
    assert len(calls) == 1
    assert benchmarks_route.LATEST_BENCHMARK_CACHE["run_count"] == 1
    assert benchmarks_route.LATEST_BENCHMARK_CACHE["recovery_rate_pct"] == 50.0
    with open(_cache_path(isolated_state), encoding="utf-8") as handle:
        persisted = json.load(handle)
    assert persisted["run_count"] == 1


def test_seed_does_not_run_when_a_summary_is_already_loaded(monkeypatch, isolated_state):
    benchmarks_route.LATEST_BENCHMARK_CACHE.update(
        {"run_count": 7, "recovery_rate_pct": 77.0, "measured_at": 1798370000.0}
    )

    def fail_run(verbose=False):
        raise AssertionError("the boot seed must not re-run when a summary exists")

    monkeypatch.setattr(benchmarks_route, "run_held_out_benchmark", fail_run)

    result = asyncio.run(benchmarks_route.seed_benchmark_summary_if_missing())

    assert result["ran"] is False
    assert benchmarks_route.LATEST_BENCHMARK_CACHE["run_count"] == 7
    assert benchmarks_route.LATEST_BENCHMARK_CACHE["measured_at"] == 1798370000.0


def test_seed_reads_a_summary_left_on_disk_by_a_previous_process(monkeypatch, isolated_state):
    """A restart that keeps the filesystem must not start a second run."""
    with open(_cache_path(isolated_state), "w", encoding="utf-8") as handle:
        json.dump({"run_count": 3, "recovery_rate_pct": 77.0, "measured_at": 1798370967.0}, handle)

    monkeypatch.setattr(benchmarks_route, "LATEST_BENCHMARK_CACHE", dict(benchmarks_route.LATEST_BENCHMARK_CACHE))
    telemetry_service._load_persisted_benchmark()
    benchmarks_route.LATEST_BENCHMARK_CACHE.update(
        {k: v for k, v in telemetry_service.LATEST_BENCHMARK_CACHE.items() if k != "run_count"}
        | {"run_count": telemetry_service.LATEST_BENCHMARK_CACHE["run_count"]}
    )

    def fail_run(verbose=False):
        raise AssertionError("a summary on disk must stop the boot seed from running")

    monkeypatch.setattr(benchmarks_route, "run_held_out_benchmark", fail_run)

    result = asyncio.run(benchmarks_route.seed_benchmark_summary_if_missing())

    assert result["ran"] is False
    assert benchmarks_route.LATEST_BENCHMARK_CACHE["run_count"] == 3


def test_lifespan_does_not_wait_for_the_seed(monkeypatch):
    """Startup must yield before the benchmark finishes, so readiness is never blocked."""
    import backend.app.main as main_module

    async def slow_seed(trace_id="tr_boot"):
        await asyncio.sleep(30)
        return {"ran": True}

    monkeypatch.setattr(benchmarks_route, "seed_benchmark_summary_if_missing", slow_seed)

    from fastapi import FastAPI

    async def run():
        app = FastAPI()
        async with main_module.lifespan(app):
            return True

    assert asyncio.run(asyncio.wait_for(run(), timeout=5)) is True
