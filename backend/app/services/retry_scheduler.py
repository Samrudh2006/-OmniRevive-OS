"""Durable scheduled retries: the step that actually executes a recovery.

Until now the pipeline decided correctly and then called
`schedule_mandate_retry`, which returned a canned dictionary saying the retry
was scheduled. Nothing was scheduled, nothing fired, and no outcome was ever
recorded - so no real recovery could be counted.

This module is the missing half. A due time is written to SQLite in the same
database as the audit ledger, a worker started with the app claims due rows
atomically, executes the gateway call, and records the outcome in the hash
chained ledger. A process restart loses nothing that the filesystem keeps: the
rows are in the database, and the worker picks up whatever is still due.

Limits, stated rather than implied: there is no Celery and no Redis on this
deployment, so the worker is an asyncio task inside the app. It runs only while
the process runs. On a host whose filesystem is replaced by a deploy, rows do
not survive that deploy, exactly like the rest of the SQLite state here.
"""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Optional

from backend.app.audit_store import audit_store
from backend.app.config import settings
from backend.app.security import get_db_connection
from backend.app.services.telemetry_service import log_system_event

PENDING = "PENDING"
CLAIMED = "CLAIMED"
EXECUTED = "EXECUTED"
FAILED = "FAILED"
CANCELLED = "CANCELLED"

_TERMINAL = {EXECUTED, FAILED, CANCELLED}


class RetryScheduler:
    """SQLite-backed queue of recovery actions waiting for their due time."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.DATABASE_PATH
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = get_db_connection(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scheduled_retries (
                    retry_id TEXT PRIMARY KEY,
                    payment_id TEXT NOT NULL,
                    merchant_id TEXT NOT NULL,
                    amount REAL NOT NULL,
                    attempt_count INTEGER NOT NULL,
                    strategy TEXT NOT NULL,
                    due_epoch REAL NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    claimed_at REAL,
                    executed_at REAL,
                    gateway_status TEXT,
                    gateway_payload TEXT,
                    last_error TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_retry_due ON scheduled_retries (status, due_epoch)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_retry_payment ON scheduled_retries (payment_id)")
            # Older databases were created before the delivery kind was carried on
            # a retry, so a test merchant's retry could not be told apart from a
            # real one. Add the column where it is missing rather than requiring
            # a new database.
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(scheduled_retries)").fetchall()}
            if "delivery_kind" not in columns:
                conn.execute("ALTER TABLE scheduled_retries ADD COLUMN delivery_kind TEXT")

    # ---- writing -----------------------------------------------------------
    def schedule(
        self,
        payment_id: str,
        merchant_id: str,
        amount: float,
        due_epoch: float,
        attempt_count: int = 1,
        strategy: str = "DELAYED_RETRY",
        delivery_kind: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Queue one recovery action for its due time. Idempotent per payment+attempt."""
        retry_id = f"rty_{uuid.uuid4().hex[:12]}"
        now = time.time()
        conn = self._get_conn()
        with conn:
            existing = conn.execute(
                "SELECT retry_id, due_epoch, status FROM scheduled_retries "
                "WHERE payment_id = ? AND attempt_count = ? AND status IN (?, ?, ?)",
                (payment_id, attempt_count, PENDING, CLAIMED, EXECUTED),
            ).fetchone()
            if existing:
                return {
                    "retry_id": existing["retry_id"],
                    "status": existing["status"],
                    "due_epoch": existing["due_epoch"],
                    "created": False,
                }
            conn.execute(
                """
                INSERT INTO scheduled_retries (
                    retry_id, payment_id, merchant_id, amount, attempt_count,
                    strategy, due_epoch, status, created_at, delivery_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    retry_id, payment_id, merchant_id, amount, attempt_count,
                    strategy, due_epoch, PENDING, now, (delivery_kind or None),
                ),
            )
        log_system_event(
            "INFO",
            "RetryScheduler",
            f"Scheduled {strategy} for {payment_id} at T+{round((due_epoch - now) / 60)}m (attempt {attempt_count})",
        )
        return {"retry_id": retry_id, "status": PENDING, "due_epoch": due_epoch, "created": True}

    # ---- claiming ----------------------------------------------------------
    def claim_due(self, now: Optional[float] = None, limit: int = 25) -> List[Dict[str, Any]]:
        """Claim rows whose time has come. One UPDATE, so two workers cannot both take a row."""
        now = time.time() if now is None else now
        conn = self._get_conn()
        with conn:
            rows = conn.execute(
                "SELECT retry_id FROM scheduled_retries WHERE status = ? AND due_epoch <= ? "
                "ORDER BY due_epoch LIMIT ?",
                (PENDING, now, limit),
            ).fetchall()
            claimed: List[Dict[str, Any]] = []
            for row in rows:
                updated = conn.execute(
                    "UPDATE scheduled_retries SET status = ?, claimed_at = ? WHERE retry_id = ? AND status = ?",
                    (CLAIMED, now, row["retry_id"], PENDING),
                )
                if updated.rowcount == 1:
                    claimed.append(dict(conn.execute(
                        "SELECT * FROM scheduled_retries WHERE retry_id = ?", (row["retry_id"],)
                    ).fetchone()))
        return claimed

    # ---- outcomes ----------------------------------------------------------
    def mark_executed(self, retry_id: str, gateway_status: str, payload: str) -> None:
        conn = self._get_conn()
        with conn:
            conn.execute(
                "UPDATE scheduled_retries SET status = ?, executed_at = ?, gateway_status = ?, gateway_payload = ? "
                "WHERE retry_id = ?",
                (EXECUTED, time.time(), gateway_status, payload, retry_id),
            )

    def mark_failed(self, retry_id: str, error: str) -> None:
        conn = self._get_conn()
        with conn:
            conn.execute(
                "UPDATE scheduled_retries SET status = ?, executed_at = ?, last_error = ? WHERE retry_id = ?",
                (FAILED, time.time(), error[:500], retry_id),
            )

    def release(self, retry_id: str) -> None:
        """Put a claimed row back so a crashed worker's row is retried, not lost."""
        conn = self._get_conn()
        with conn:
            conn.execute(
                "UPDATE scheduled_retries SET status = ?, claimed_at = NULL WHERE retry_id = ? AND status = ?",
                (PENDING, retry_id, CLAIMED),
            )

    # ---- reading -----------------------------------------------------------
    def get(self, retry_id: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM scheduled_retries WHERE retry_id = ?", (retry_id,)).fetchone()
        return dict(row) if row else None

    def list_for_merchant(self, merchant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """This merchant's retries, newest due time first, for its own view."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM scheduled_retries WHERE merchant_id = ? ORDER BY due_epoch DESC LIMIT ?",
            (merchant_id, max(1, min(int(limit), 200))),
        ).fetchall()
        return [dict(row) for row in rows]

    def pending_count(self, merchant_id: str) -> int:
        conn = self._get_conn()
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM scheduled_retries WHERE merchant_id = ? AND status IN (?, ?)",
            (merchant_id, PENDING, CLAIMED),
        ).fetchone()
        return int(row["n"])

    def stats(self) -> Dict[str, Any]:
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n, COALESCE(SUM(amount), 0) AS amount FROM scheduled_retries GROUP BY status"
        ).fetchall()
        by_status = {row["status"]: {"count": row["n"], "amount_inr": round(row["amount"], 2)} for row in rows}
        now = time.time()
        due = conn.execute(
            "SELECT COUNT(*) AS n FROM scheduled_retries WHERE status = ? AND due_epoch <= ?", (PENDING, now)
        ).fetchone()["n"]
        return {"by_status": by_status, "due_now": due, "generated_at": now}


retry_scheduler = RetryScheduler()


def execute_due_retry(row: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one claimed row through the gateway and record the outcome.

    The gateway call is the real one. When no credential is configured the
    adapter says so and this records a failure with that reason, because a
    recovery that did not happen must never be counted as one.
    """
    from backend.app.gateways import default_gateway  # local import: avoids a cycle at import time

    payment_id = row["payment_id"]
    merchant_id = row["merchant_id"]
    trace_id = f"tr_retry_{row['retry_id'][-8:]}"
    gateway = default_gateway

    try:
        result = gateway.execute_scheduled_retry(
            payment_id=payment_id,
            amount=row["amount"],
            attempt_count=row["attempt_count"],
        )
    except Exception as exc:  # a gateway exception is an outcome, not a crash
        result = {"success": False, "status": "GATEWAY_ERROR", "reason": f"{type(exc).__name__}: {exc}"}

    succeeded = bool(result.get("success"))
    status = str(result.get("status") or ("EXECUTED" if succeeded else "FAILED"))

    audit_store.record_event(
        trace_id=trace_id,
        merchant_id=merchant_id,
        payment_id=payment_id,
        event_type="retry.executed" if succeeded else "retry.failed",
        failure_class="NONE" if succeeded else "RETRY_NOT_EXECUTED",
        decision={
            "retry_id": row["retry_id"],
            "attempt_count": row["attempt_count"],
            "strategy": row["strategy"],
            # Which rail actually ran, so a confirmed rate can be split into
            # real gateway confirmations and heuristic ones.
            "rail": result.get("rail"),
            "rail_kind": result.get("rail_kind"),
            "moves_money": result.get("moves_money"),
            # Carried from the delivery that queued this retry, so a test
            # merchant's retry is labelled as test traffic in its own ledger.
            "delivery_kind": row.get("delivery_kind"),
        },
        policy_verdict="EXECUTED" if succeeded else "FAILED",
        action_taken="EXECUTE_SCHEDULED_RETRY",
        gateway_result=result,
    )

    import json as _json

    if succeeded:
        retry_scheduler.mark_executed(row["retry_id"], status, _json.dumps(result, default=str)[:4000])
    else:
        retry_scheduler.mark_failed(row["retry_id"], str(result.get("reason") or status))
    try:
        from backend.app.services.telemetry_service import record_scheduled_retry

        record_scheduled_retry(status, str(result.get("rail_kind") or "UNKNOWN"))
    except Exception:  # metrics must never break an execution
        pass

    log_system_event(
        "INFO" if succeeded else "WARNING",
        "RetryScheduler",
        f"Retry {row['retry_id']} for {payment_id}: {status}"
        + ("" if succeeded else f" ({result.get('reason')})"),
        trace_id=trace_id,
    )
    return {"retry_id": row["retry_id"], "executed": succeeded, "status": status, "result": result}


def run_due_retries_once(now: Optional[float] = None, limit: int = 25) -> Dict[str, Any]:
    """One pass: claim what is due and execute it. Used by the worker and by tests."""
    claimed = retry_scheduler.claim_due(now=now, limit=limit)
    outcomes = []
    for row in claimed:
        try:
            outcomes.append(execute_due_retry(row))
        except Exception as exc:  # never let one bad row stop the pass
            retry_scheduler.release(row["retry_id"])
            log_system_event("ERROR", "RetryScheduler", f"Retry {row['retry_id']} crashed: {exc}")
    try:
        from backend.app.services.telemetry_service import record_retry_queue_depth

        record_retry_queue_depth(retry_scheduler.stats()["by_status"].get(PENDING, {}).get("count", 0))
    except Exception:  # a metrics probe must never stop a pass
        pass

    return {"claimed": len(claimed), "outcomes": outcomes}


def worker_interval_seconds() -> float:
    try:
        return max(1.0, float(os.getenv("RETRY_WORKER_INTERVAL_SECONDS", "5")))
    except ValueError:
        return 5.0


async def run_retry_worker() -> None:
    """Poll for due retries for as long as the process lives."""
    import asyncio

    interval = worker_interval_seconds()
    log_system_event("INFO", "RetryScheduler", f"Retry worker started, polling every {interval:g}s")
    while True:
        try:
            await asyncio.to_thread(run_due_retries_once)
        except Exception as exc:
            log_system_event("ERROR", "RetryScheduler", f"Retry worker pass failed: {type(exc).__name__}: {exc}")
        await asyncio.sleep(interval)
