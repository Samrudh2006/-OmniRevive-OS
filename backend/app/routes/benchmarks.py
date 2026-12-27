import time
import uuid
from threading import Lock
from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from benchmarks.benchmark_runner import run_held_out_benchmark
from backend.app.services.telemetry_service import (
    log_system_event,
    LATEST_BENCHMARK_CACHE,
    persist_latest_benchmark
)

router = APIRouter()
_CACHE_LOCK = Lock()

def _build_summary(results: dict) -> dict:
    """The one place a run becomes the published summary.

    Both the manual endpoint and the boot seed call this, so a number that
    appears on the page always comes from the same code path a person triggers.
    """
    return {
            "benchmark_cohort": "100_case_held_out",
            "is_simulated": True,
            "measured_at": time.time(),
            "total_transactions": results["total_records"],
            "at_risk_gmv": results["total_at_risk_gmv"],
            "recovered_gmv": results["recovered_gmv"],
            "recovery_rate_pct": results["recovered_count"] / results["total_records"] * 100,
            "gmv_recovery_rate_pct": results["gmv_recovery_rate_pct"],
            "classification_accuracy_pct": results["classification_accuracy_pct"],
            "mean_latency_ms": results["mean_latency_ms"],
            "false_positive_cost_inr": results["false_positive_overhead_inr"],
            "human_escalations": results["human_escalations"],
            "safety_suppressions": results["safety_suppressions"],
            "quiet_hour_deferrals": results["quiet_hour_deferrals"],
            "breakdown": results["category_stats"],
        }


def _publish_summary(summary: dict) -> dict:
    """Publish and persist a finished summary under the cache lock."""
    with _CACHE_LOCK:
        summary = dict(summary)
        summary["run_count"] = LATEST_BENCHMARK_CACHE["run_count"] + 1
        LATEST_BENCHMARK_CACHE.update(summary)
        # Keep the measured numbers across a restart: the host recycles this
        # process on every deploy, and the public page reads this cache.
        # Limit worth knowing: the file sits on the same filesystem as the
        # SQLite database, so it survives a process restart that keeps the
        # instance but not a deploy that replaces the instance and its disk.
        persist_latest_benchmark(summary)
    return summary


async def seed_benchmark_summary_if_missing(trace_id: str = "tr_boot") -> dict:
    """Run the held-out benchmark once at boot when no summary exists on disk.

    A summary on disk means a real measurement already exists, so nothing is
    re-run: the boot must never overwrite a measurement with a fresher one.
    Callers schedule this off the startup path, so readiness never waits for it.
    """
    if LATEST_BENCHMARK_CACHE.get("run_count"):
        return {"ran": False, "reason": "summary already present"}
    log_system_event("INFO", "Benchmark", "No benchmark summary on disk; running the held-out cohort once at boot", trace_id=trace_id)
    results = await run_in_threadpool(run_held_out_benchmark, verbose=False)
    summary = _publish_summary(_build_summary(results))
    log_system_event(
        "INFO",
        "Benchmark",
        f"Boot benchmark completed: {summary['recovery_rate_pct']:.2f}% net recovery across 100 cases",
        trace_id=trace_id,
    )
    return {"ran": True, "run_count": summary["run_count"]}


@router.post("/api/v1/benchmark/run", tags=["Production Benchmarks"], summary="Trigger 100-Batch Recovery Benchmark")
async def trigger_benchmark_run(request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    log_system_event("INFO", "Benchmark", "Initiated 100-batch dynamic held-out evaluation", trace_id=trace_id)
    results = await run_in_threadpool(run_held_out_benchmark, verbose=False)
    summary = _publish_summary(_build_summary(results))

    log_system_event(
        "INFO",
        "Benchmark",
        f"Benchmark completed: {summary['recovery_rate_pct']:.2f}% net recovery across 100 cases",
        trace_id=trace_id
    )

    return {
        "success": True,
        "data": {
            "summary": summary,
            "raw_metrics": results
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/benchmark/latest", tags=["Production Benchmarks"], summary="Fetch Latest Benchmark Metrics")
async def get_latest_benchmark(request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    with _CACHE_LOCK:
        summary = dict(LATEST_BENCHMARK_CACHE)
    return {
        "success": True,
        "data": summary,
        "trace_id": trace_id,
        "timestamp": time.time()
    }
