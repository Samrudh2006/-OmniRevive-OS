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

@router.post("/api/v1/benchmark/run", tags=["Production Benchmarks"], summary="Trigger 100-Batch Recovery Benchmark")
async def trigger_benchmark_run(request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    log_system_event("INFO", "Benchmark", "Initiated 100-batch dynamic held-out evaluation", trace_id=trace_id)
    results = await run_in_threadpool(run_held_out_benchmark, verbose=False)
    with _CACHE_LOCK:
        summary = {
            "benchmark_cohort": "100_case_held_out",
            "is_simulated": True,
            "run_count": LATEST_BENCHMARK_CACHE["run_count"] + 1,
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
        LATEST_BENCHMARK_CACHE.update(summary)
        # Keep the measured numbers across a restart: the host recycles this
        # process on every deploy, and the public page reads this cache.
        persist_latest_benchmark(summary)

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
