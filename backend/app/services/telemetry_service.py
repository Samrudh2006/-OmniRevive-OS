import json
import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
from prometheus_client import Counter, Gauge, Histogram

try:
    import structlog
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer()
        ]
    )
    s_logger = structlog.get_logger()
except ImportError:
    class _FallbackStructlog:
        def info(self, msg, **kwargs):
            logging.getLogger("OmniRevive").info(f"{msg} {kwargs}")
        def warning(self, msg, **kwargs):
            logging.getLogger("OmniRevive").warning(f"{msg} {kwargs}")
        def error(self, msg, **kwargs):
            logging.getLogger("OmniRevive").error(f"{msg} {kwargs}")
    s_logger = _FallbackStructlog()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("OmniRevive")

# Prometheus Metrics Definitions for Production SRE Telemetry
RECOVERY_REQUESTS_TOTAL = Counter(
    "omnirevive_recovery_requests_total",
    "Total count of revenue recovery requests processed",
    ["status", "failure_class"]
)
RECOVERY_INITIATED_GMV_INR = Counter(
    "omnirevive_recovery_initiated_gmv_inr_total",
    "Total GMV in INR where recovery links or delayed retries were initiated (not yet payment confirmed)"
)
PAYMENT_CONFIRMED_RECOVERED_GMV_INR = Counter(
    "omnirevive_payment_confirmed_recovered_gmv_inr_total",
    "Total GMV in INR confirmed recovered by payment.captured gateway events"
)
SETTLEMENT_CONFIRMED_GMV_INR = Counter(
    "omnirevive_settlement_confirmed_gmv_inr_total",
    "Total GMV in INR confirmed settled by payment.settled gateway settlement events"
)
# Backward-compatible alias bound strictly to payment-confirmed recovered GMV (never initiation)
RECOVERED_GMV_INR = PAYMENT_CONFIRMED_RECOVERED_GMV_INR

SCHEDULED_RETRIES_TOTAL = Counter(
    "omnirevive_scheduled_retries_total",
    "Scheduled retries that the worker executed, by outcome and by whether the rail that ran can move money",
    ["status", "rail_kind"],
)
SCHEDULED_RETRIES_PENDING = Gauge(
    "omnirevive_scheduled_retries_pending",
    "Rows waiting in the retry queue for their due time",
)
DIAGNOSTIC_LATENCY_HISTOGRAM = Histogram(
    "omnirevive_diagnostic_latency_seconds",
    "End-to-end diagnostic and hazard window latency in seconds",
    buckets=[0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0]
)
IDEMPOTENCY_COLLISIONS_TOTAL = Counter(
    "omnirevive_idempotency_collisions_total",
    "Total count of concurrent duplicate attacks blocked by distributed mutex"
)

def _publish_zero_baselines() -> None:
    """Put the counters a reader needs on the exposition before anything fires.

    Prometheus omits a counter that has never been incremented, so a fresh
    deployment published no confirmed-recovery sample at all: a reader could not
    tell "zero recoveries" from "this build does not count them". Zero is a
    measurement and it belongs in the exposition.
    """
    for counter in (
        RECOVERY_INITIATED_GMV_INR,
        PAYMENT_CONFIRMED_RECOVERED_GMV_INR,
        SETTLEMENT_CONFIRMED_GMV_INR,
        IDEMPOTENCY_COLLISIONS_TOTAL,
    ):
        counter.inc(0)
    SCHEDULED_RETRIES_PENDING.set(0)
    for status in ("EXECUTED", "FAILED"):
        for rail_kind in ("REAL_GATEWAY", "REAL_GATEWAY_UNCONFIGURED", "HEURISTIC"):
            SCHEDULED_RETRIES_TOTAL.labels(status=status, rail_kind=rail_kind).inc(0)


_publish_zero_baselines()

#: When this process started counting. The counters live in this process, and
#: the database they accompany is on the container disk, so a restart or a
#: deploy begins a new window rather than continuing the old one.
PROCESS_STARTED_AT = time.time()

#: When the ledger this process read at boot begins, or None when nothing was
#: read. The counters' window is "since the ledger began", not "since this
#: process started", once they are seeded from it.
LEDGER_WINDOW_START: Optional[float] = None

_STATS_LOCK = threading.Lock()
LIVE_TELEMETRY_STATS: Dict[str, Any] = {
    "recovery_initiated_count": 0,
    "recovery_initiated_gmv_inr": 0.0,
    "payment_confirmed_count": 0,
    "payment_confirmed_gmv_inr": 0.0,
    "payment_confirmed_test_count": 0,
    "payment_confirmed_test_gmv_inr": 0.0,
    "recovery_initiated_test_count": 0,
    "settlement_confirmed_count": 0,
    "settlement_confirmed_gmv_inr": 0.0,
    "at_risk_gmv_ingested_inr": 0.0,
    "human_escalations_count": 0,
    "idempotency_collisions": 0,
    "trai_outreach_evaluations": 0,
    "trai_quiet_hours_blocked": 0,
    "trai_violations": 0,
    "cedar_allows": 0,
    "cedar_denials": 0,
    "latency_samples_ms": [],
}


def seed_counters_from_ledger(events) -> Dict[str, Any]:
    """Start the counters from what the ledger already holds.

    The counters live in this process, so a plain restart used to zero them
    while the ledger on disk still had every row. Reading the ledger at boot
    means a restart keeps the numbers; only a deploy, which replaces the disk,
    starts from zero - and the dashboard says so.
    """
    global LEDGER_WINDOW_START
    initiated = 0
    confirmed = 0
    initiated_gmv = 0.0
    confirmed_gmv = 0.0
    earliest: Optional[float] = None

    def _amount(event: Dict[str, Any]) -> float:
        for source in (event.get("gateway_result") or {}, event.get("decision") or {}):
            if isinstance(source, str):
                try:
                    source = json.loads(source)
                except Exception:
                    continue
            if isinstance(source, dict):
                for key in ("amount_inr", "amount"):
                    value = source.get(key)
                    if value is not None:
                        try:
                            return float(value)
                        except (TypeError, ValueError):
                            pass
        return 0.0

    try:
        from backend.app.services.merchant_registry import merchant_registry
    except Exception:  # pragma: no cover
        merchant_registry = None

    def _is_test(event: Dict[str, Any]) -> bool:
        decision = event.get("decision")
        if isinstance(decision, str):
            try:
                decision = json.loads(decision)
            except Exception:
                decision = {}
        kind = (decision or {}).get("delivery_kind")
        if kind:
            return str(kind).upper() == "TEST"
        if merchant_registry is not None:
            try:
                return merchant_registry.is_test_merchant(event.get("merchant_id"))
            except Exception:
                return False
        return False

    test_confirmed = 0
    test_confirmed_gmv = 0.0
    test_initiated = 0

    for event in events or []:
        ts = event.get("timestamp")
        if isinstance(ts, (int, float)) and (earliest is None or ts < earliest):
            earliest = float(ts)
        event_type = event.get("event_type")
        if event_type == "payment.failed":
            if _is_test(event):
                test_initiated += 1
            else:
                initiated += 1
                initiated_gmv += _amount(event)
        elif event_type == "payment.captured":
            if _is_test(event):
                test_confirmed += 1
                test_confirmed_gmv += _amount(event)
            else:
                confirmed += 1
                confirmed_gmv += _amount(event)

    LEDGER_WINDOW_START = earliest

    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["recovery_initiated_count"] = initiated
        LIVE_TELEMETRY_STATS["recovery_initiated_gmv_inr"] = initiated_gmv
        LIVE_TELEMETRY_STATS["payment_confirmed_count"] = confirmed
        LIVE_TELEMETRY_STATS["payment_confirmed_gmv_inr"] = confirmed_gmv
        LIVE_TELEMETRY_STATS["payment_confirmed_test_count"] = test_confirmed
        LIVE_TELEMETRY_STATS["payment_confirmed_test_gmv_inr"] = test_confirmed_gmv
        LIVE_TELEMETRY_STATS["recovery_initiated_test_count"] = test_initiated

    return {
        "recovery_initiated_count": initiated,
        "recovery_initiated_gmv_inr": round(initiated_gmv, 2),
        "payment_confirmed_count": confirmed,
        "payment_confirmed_gmv_inr": round(confirmed_gmv, 2),
        "payment_confirmed_test_count": test_confirmed,
        "payment_confirmed_test_gmv_inr": round(test_confirmed_gmv, 2),
        "recovery_initiated_test_count": test_initiated,
        "ledger_window_start": earliest,
    }


def record_boot(events_at_boot: int, seeded: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Write this process's start into the ledger.

    Without it, "did the data survive the last deploy" cannot be answered from
    inside the service: the log buffer holds only the current instance.
    """
    from backend.app.audit_store import audit_store

    try:
        return audit_store.record_event(
            trace_id="tr_boot",
            merchant_id="system",
            payment_id="instance_boot",
            event_type="deployment.boot",
            failure_class="NONE",
            decision={
                "instance_started_at": time.time(),
                "ledger_events_at_boot": int(events_at_boot),
                "counters_seeded": seeded,
            },
            policy_verdict="INFO",
            action_taken="BOOT",
            gateway_result={"status": "started"},
        )
    except Exception as exc:  # a boot record must never stop the process starting
        logger.error(f"[BOOT] Could not record the boot: {type(exc).__name__}: {exc}")
        return None


def record_recovery_at_risk(amount_inr: float) -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["at_risk_gmv_ingested_inr"] += float(amount_inr)


def record_recovery_initiated(amount_inr: float, is_test: bool = False) -> None:
    with _STATS_LOCK:
        if is_test:
            LIVE_TELEMETRY_STATS["recovery_initiated_test_count"] += 1
            return
        LIVE_TELEMETRY_STATS["recovery_initiated_count"] += 1
        LIVE_TELEMETRY_STATS["recovery_initiated_gmv_inr"] += float(amount_inr)


def record_payment_confirmed(amount_inr: float, is_test: bool = False) -> None:
    with _STATS_LOCK:
        if is_test:
            LIVE_TELEMETRY_STATS["payment_confirmed_test_count"] += 1
            LIVE_TELEMETRY_STATS["payment_confirmed_test_gmv_inr"] += float(amount_inr)
            return
        LIVE_TELEMETRY_STATS["payment_confirmed_count"] += 1
        LIVE_TELEMETRY_STATS["payment_confirmed_gmv_inr"] += float(amount_inr)


def record_settlement_confirmed(amount_inr: float) -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["settlement_confirmed_count"] += 1
        LIVE_TELEMETRY_STATS["settlement_confirmed_gmv_inr"] += float(amount_inr)


def record_human_escalation() -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["human_escalations_count"] += 1


def record_idempotency_collision() -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["idempotency_collisions"] += 1


def record_trai_evaluation(deferred_quiet_hours: bool = False, violation: bool = False) -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["trai_outreach_evaluations"] += 1
        if deferred_quiet_hours:
            LIVE_TELEMETRY_STATS["trai_quiet_hours_blocked"] += 1
        if violation:
            LIVE_TELEMETRY_STATS["trai_violations"] += 1


def record_cedar_evaluation(decision: str) -> None:
    with _STATS_LOCK:
        if decision == "ALLOW":
            LIVE_TELEMETRY_STATS["cedar_allows"] += 1
        else:
            LIVE_TELEMETRY_STATS["cedar_denials"] += 1


def record_scheduled_retry(status: str, rail_kind: str) -> None:
    """One executed retry, tagged with the rail that ran it.

    A rate can be split by rail from these numbers alone: a status of EXECUTED
    on a HEURISTIC rail means the rail answered without moving money, which is
    never a recovery.
    """
    SCHEDULED_RETRIES_TOTAL.labels(status=str(status or "UNKNOWN"), rail_kind=str(rail_kind or "UNKNOWN")).inc()


def record_retry_queue_depth(pending: int) -> None:
    SCHEDULED_RETRIES_PENDING.set(max(0, int(pending)))


def record_latency_sample(latency_ms: float) -> None:
    with _STATS_LOCK:
        samples = LIVE_TELEMETRY_STATS["latency_samples_ms"]
        samples.append(float(latency_ms))
        if len(samples) > 500:
            samples.pop(0)


def get_measured_telemetry_snapshot() -> Dict[str, Any]:
    with _STATS_LOCK:
        samples = list(LIVE_TELEMETRY_STATS["latency_samples_ms"])
        mean_latency_ms = round(sum(samples) / len(samples), 2) if samples else None
        trai_evals = LIVE_TELEMETRY_STATS["trai_outreach_evaluations"]
        trai_violations = LIVE_TELEMETRY_STATS["trai_violations"]
        trai_compliance_pct = (
            round(((trai_evals - trai_violations) / trai_evals) * 100.0, 2)
            if trai_evals > 0
            else None
        )
        init_count = LIVE_TELEMETRY_STATS["recovery_initiated_count"]
        confirmed_count = LIVE_TELEMETRY_STATS["payment_confirmed_count"]
        confirmed_rate_pct = (
            round((confirmed_count / init_count) * 100.0, 2)
            if init_count > 0
            else None
        )
        return {
            "counted_since_epoch": LEDGER_WINDOW_START or PROCESS_STARTED_AT,
            "counted_basis": "ledger" if LEDGER_WINDOW_START else "process",
            "latency_sample_count": len(samples),
            "recovery_initiated_count": init_count,
            "recovery_initiated_gmv_inr": round(LIVE_TELEMETRY_STATS["recovery_initiated_gmv_inr"], 2),
            "payment_confirmed_count": confirmed_count,
            "payment_confirmed_test_count": LIVE_TELEMETRY_STATS["payment_confirmed_test_count"],
            "payment_confirmed_test_gmv_inr": round(LIVE_TELEMETRY_STATS["payment_confirmed_test_gmv_inr"], 2),
            "recovery_initiated_test_count": LIVE_TELEMETRY_STATS["recovery_initiated_test_count"],
            "payment_confirmed_gmv_inr": round(LIVE_TELEMETRY_STATS["payment_confirmed_gmv_inr"], 2),
            "settlement_confirmed_count": LIVE_TELEMETRY_STATS["settlement_confirmed_count"],
            "settlement_confirmed_gmv_inr": round(LIVE_TELEMETRY_STATS["settlement_confirmed_gmv_inr"], 2),
            "at_risk_gmv_ingested_inr": round(LIVE_TELEMETRY_STATS["at_risk_gmv_ingested_inr"], 2),
            "payment_confirmed_recovery_rate_pct": confirmed_rate_pct,
            "human_escalations_count": LIVE_TELEMETRY_STATS["human_escalations_count"],
            "idempotency_collisions": LIVE_TELEMETRY_STATS["idempotency_collisions"],
            "trai_outreach_evaluations": trai_evals,
            "trai_quiet_hours_blocked": LIVE_TELEMETRY_STATS["trai_quiet_hours_blocked"],
            "trai_violations": trai_violations,
            "trai_compliance_pct": trai_compliance_pct,
            "cedar_allows": LIVE_TELEMETRY_STATS["cedar_allows"],
            "cedar_denials": LIVE_TELEMETRY_STATS["cedar_denials"],
            "mean_latency_ms": mean_latency_ms,
        }


LIVE_LOGS_BUFFER: List[Dict[str, Any]] = []


def log_system_event(level: str, module: str, message: str, trace_id: str = "tr_system", details: Optional[Dict[str, Any]] = None):
    s_logger.info(message, module=module, trace_id=trace_id, details=details or {})
    now_ist = time.strftime("%d %b %Y, %I:%M:%S %p", time.gmtime(time.time() + 5.5 * 3600))
    entry = {
        "id": f"log_{uuid.uuid4().hex[:8]}",
        "timestamp": now_ist,
        "epoch": time.time(),
        "level": level.upper(),
        "module": module,
        "message": message,
        "trace_id": trace_id,
        "details": details or {}
    }
    LIVE_LOGS_BUFFER.insert(0, entry)
    if len(LIVE_LOGS_BUFFER) > 200:
        LIVE_LOGS_BUFFER.pop()


log_system_event("INFO", "Bootstrap", "OmniRevive-OS Control Plane initialized in simulation mode.")
log_system_event("INFO", "Security", "HMAC SHA-256 Verifier & Distributed Idempotency Mutex active.")
log_system_event("INFO", "Policy", "TRAI Quiet Hours (21:00-09:00 IST) & Discount Clamping (<=10%, <=500 INR) active.")

# The latest completed run, separate from measured merchant payment telemetry.
LATEST_BENCHMARK_CACHE = {"is_simulated": True, "benchmark_cohort": "100_case_held_out", "run_count": 0}

# The summary is also kept on disk. The host restarts this process on every deploy
# and on idle recycles, and a memory-only cache drops the measured numbers back to
# "no benchmark run yet" on the public page each time that happens.
BENCHMARK_CACHE_FILENAME = "latest_benchmark.json"


def _benchmark_cache_path() -> str:
    """The newest summary sits beside the SQLite database, so both move together."""
    database_path = os.getenv("DATABASE_PATH", "recovery_audit.db")
    return os.path.join(os.path.dirname(os.path.abspath(database_path)), BENCHMARK_CACHE_FILENAME)


def persist_latest_benchmark(summary: Dict[str, Any]) -> None:
    """Write the newest benchmark summary next to the SQLite database.

    A write failure is logged and swallowed: a read-only or full disk must never
    fail the benchmark run the caller has just completed.
    """
    path = _benchmark_cache_path()
    tmp_path = f"{path}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(summary, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except OSError as exc:
        logger.warning(f"[BENCHMARK] Could not persist the newest summary: {type(exc).__name__}: {exc}")


def _load_persisted_benchmark() -> None:
    """Restore the newest summary at import time so a restart keeps the numbers."""
    try:
        with open(_benchmark_cache_path(), "r", encoding="utf-8") as handle:
            stored = json.load(handle)
    except (OSError, ValueError):
        return
    if isinstance(stored, dict) and stored.get("run_count"):
        LATEST_BENCHMARK_CACHE.update(stored)


_load_persisted_benchmark()

ACTIVE_SECURITY_ALERTS = [
    {
        "id": "alt_01",
        "severity": "HIGH",
        "title": "Suspicious Velocity Spike Detected (Simulated Rule Drill)",
        "description": "5 rapid card declines within 60s from IP 192.168.1.104. Automated defense triggered: Outreach suppressed and rerouted to fraud team.",
        "timestamp": "Sample fixture",
        "status": "CONTAINED",
        "action_taken": "SAFETY_SUPPRESSION"
    },
    {
        "id": "alt_02",
        "severity": "MEDIUM",
        "title": "HDFC Gateway Latency Spike (Simulated Fixture)",
        "description": "Issuing bank HDFC node response time exceeded 4500ms. Recovery hazard model shifted retry windows to +45m peak.",
        "timestamp": "Sample fixture",
        "status": "MONITORING",
        "action_taken": "HAZARD_PEAK_SHIFT"
    }
]
