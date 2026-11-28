import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
from prometheus_client import Counter, Histogram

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

DIAGNOSTIC_LATENCY_HISTOGRAM = Histogram(
    "omnirevive_diagnostic_latency_seconds",
    "End-to-end diagnostic and hazard window latency in seconds",
    buckets=[0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0]
)
IDEMPOTENCY_COLLISIONS_TOTAL = Counter(
    "omnirevive_idempotency_collisions_total",
    "Total count of concurrent duplicate attacks blocked by distributed mutex"
)

_STATS_LOCK = threading.Lock()
LIVE_TELEMETRY_STATS: Dict[str, Any] = {
    "recovery_initiated_count": 0,
    "recovery_initiated_gmv_inr": 0.0,
    "payment_confirmed_count": 0,
    "payment_confirmed_gmv_inr": 0.0,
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


def record_recovery_at_risk(amount_inr: float) -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["at_risk_gmv_ingested_inr"] += float(amount_inr)


def record_recovery_initiated(amount_inr: float) -> None:
    with _STATS_LOCK:
        LIVE_TELEMETRY_STATS["recovery_initiated_count"] += 1
        LIVE_TELEMETRY_STATS["recovery_initiated_gmv_inr"] += float(amount_inr)


def record_payment_confirmed(amount_inr: float) -> None:
    with _STATS_LOCK:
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
            "recovery_initiated_count": init_count,
            "recovery_initiated_gmv_inr": round(LIVE_TELEMETRY_STATS["recovery_initiated_gmv_inr"], 2),
            "payment_confirmed_count": confirmed_count,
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


log_system_event("INFO", "Bootstrap", "OmniRevive-OS Control Plane initialized in Sandbox/Test Mode.")
log_system_event("INFO", "Security", "HMAC SHA-256 Verifier & Distributed Idempotency Mutex active.")
log_system_event("INFO", "Policy", "TRAI Quiet Hours (21:00-09:00 IST) & Discount Clamping (<=10%, <=500 INR) active.")

# Synthetic cohort reference only (distinct from live runtime telemetry)
LATEST_BENCHMARK_CACHE = {
    "total_transactions": 100,
    "at_risk_gmv": 983603.69,
    "recovered_gmv": 415450.31,
    "recovery_rate_pct": 77.0,
    "gmv_recovery_rate_pct": 42.24,
    "false_positive_cost_inr": 135.0,
    "human_escalations": 10,
    "safety_suppressions": 0,
    "idempotency_violations": 0,
    "policy_violations": 0,
    "avg_decision_latency_sec": 0.25,
    "is_simulated": True,
    "benchmark_cohort": "100_case_held_out",
    "breakdown": {
        "bank_outage": {"label": "Bank Outage", "cases": 35, "percentage": 35, "color": "#2563eb"},
        "soft_declines": {"label": "Soft Declines", "cases": 25, "percentage": 25, "color": "#8b5cf6"},
        "expired_tokens": {"label": "Expired Tokens", "cases": 20, "percentage": 20, "color": "#f97316"},
        "drop_offs": {"label": "Drop-offs", "cases": 10, "percentage": 10, "color": "#06b6d4"},
        "fraud_spikes": {"label": "Fraud Spikes", "cases": 10, "percentage": 10, "color": "#ef4444"}
    }
}

ACTIVE_SECURITY_ALERTS = [
    {
        "id": "alt_01",
        "severity": "HIGH",
        "title": "Suspicious Velocity Spike Detected (Simulated Rule Drill)",
        "description": "5 rapid card declines within 60s from IP 192.168.1.104. Automated defense triggered: Outreach suppressed and rerouted to fraud team.",
        "timestamp": "Sandbox Fixture",
        "status": "CONTAINED",
        "action_taken": "SAFETY_SUPPRESSION"
    },
    {
        "id": "alt_02",
        "severity": "MEDIUM",
        "title": "HDFC Gateway Latency Spike (Simulated Fixture)",
        "description": "Issuing bank HDFC node response time exceeded 4500ms. Recovery hazard model shifted retry windows to +45m peak.",
        "timestamp": "Sandbox Fixture",
        "status": "MONITORING",
        "action_taken": "HAZARD_PEAK_SHIFT"
    }
]
