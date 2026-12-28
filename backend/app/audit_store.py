from contextlib import closing
import sqlite3
import time
import json
import logging
import uuid
import hashlib
from typing import Dict, Any, List, Optional, Tuple
from backend.app.config import settings
from backend.app.merkle_proof import (
    build_merkle_root_snapshot,
    verify_signed_merkle_root_snapshot,
)
from backend.app.pqc_merkle import PQCMerkleKeyring
from backend.app.security import get_db_connection

logger = logging.getLogger("OmniRevive.Audit")

GENESIS_HASH = "0" * 64

class CryptographicAuditLedger:
    """
    Immutable, Cryptographically Chained Decision Audit Ledger backed by SQLite WAL mode.
    Guarantees non-repudiable auditability where any database tampering breaks the hash chain.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.DATABASE_PATH
        self._pqc_keyring = PQCMerkleKeyring()
        self._init_db()

    def _init_db(self):
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_chain_ledger (
                    sequence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    trace_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    merchant_id TEXT NOT NULL,
                    merchant_api_key_id TEXT DEFAULT 'default_key',
                    payment_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    failure_class TEXT,
                    decision_json TEXT NOT NULL,
                    policy_verdict TEXT NOT NULL,
                    action_taken TEXT NOT NULL,
                    gateway_result_json TEXT,
                    prev_hash TEXT NOT NULL,
                    current_hash TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_pay ON audit_chain_ledger (payment_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_trace ON audit_chain_ledger (trace_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_seq ON audit_chain_ledger (sequence_id)")

            with closing(conn.cursor()) as cursor:
                cursor.execute("PRAGMA table_info(audit_chain_ledger);")
                cols = [c[1] for c in cursor.fetchall()]
            if "merchant_api_key_id" not in cols:
                conn.execute("ALTER TABLE audit_chain_ledger ADD COLUMN merchant_api_key_id TEXT DEFAULT 'default_key';")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_merch ON audit_chain_ledger (merchant_id, merchant_api_key_id)")

    def _get_latest_hash(self, conn: sqlite3.Connection) -> str:
        with closing(conn.cursor()) as cursor:
            cursor.execute("SELECT current_hash FROM audit_chain_ledger ORDER BY sequence_id DESC LIMIT 1")
            row = cursor.fetchone()
        return row[0] if row else GENESIS_HASH

    @staticmethod
    def compute_canonical_hash(prev_hash: str, payload_dict: Dict[str, Any]) -> str:
        """
        Computes SHA-256 over canonicalized JSON representation of the event payload chained to prev_hash.
        """
        canonical_str = json.dumps(payload_dict, sort_keys=True, separators=(',', ':'))
        hash_input = f"{prev_hash}|{canonical_str}".encode("utf-8")
        return hashlib.sha256(hash_input).hexdigest()

    def record_event(
        self,
        trace_id: str,
        merchant_id: str,
        payment_id: str,
        event_type: str,
        failure_class: str,
        decision: Dict[str, Any],
        policy_verdict: str,
        action_taken: str,
        gateway_result: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        self._init_db()
        conn = get_db_connection(self.db_path)
        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        now = time.time()

        with conn:
            # Take the write lock BEFORE reading the chain head. Without it, concurrent writers read the same
            # prev_hash and fork the chain (reported as tampering). BEGIN IMMEDIATE serialises them.
            conn.execute("BEGIN IMMEDIATE")
            prev_hash = self._get_latest_hash(conn)
            
            canonical_payload = {
                "event_id": event_id,
                "trace_id": trace_id,
                "timestamp": now,
                "merchant_id": merchant_id,
                "payment_id": payment_id,
                "event_type": event_type,
                "failure_class": failure_class,
                "decision": decision,
                "policy_verdict": policy_verdict,
                "action_taken": action_taken,
                "gateway_result": gateway_result or {}
            }
            
            current_hash = self.compute_canonical_hash(prev_hash, canonical_payload)

            conn.execute("""
                INSERT INTO audit_chain_ledger (
                    event_id, trace_id, timestamp, merchant_id, payment_id,
                    event_type, failure_class, decision_json, policy_verdict,
                    action_taken, gateway_result_json, prev_hash, current_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event_id,
                trace_id,
                now,
                merchant_id,
                payment_id,
                event_type,
                failure_class,
                json.dumps(decision),
                policy_verdict,
                action_taken,
                json.dumps(gateway_result or {}),
                prev_hash,
                current_hash
            ))

        logger.info(f"[AUDIT_CHAIN] Committed Event {event_id} | Hash: {current_hash[:12]}... | Action: {action_taken}")
        return {
            "event_id": event_id,
            "current_hash": current_hash,
            "prev_hash": prev_hash,
            "timestamp": now
        }

    def verify_chain_integrity(self) -> Dict[str, Any]:
        """
        Cryptographically verifies the entire audit hash chain from Genesis to Head.
        Returns validation status, verified block count, and any tampering detection.
        """
        self._init_db()
        conn = get_db_connection(self.db_path)
        with closing(conn.cursor()) as cursor:
            cursor.execute("""
                SELECT sequence_id, event_id, trace_id, timestamp, merchant_id,
                       payment_id, event_type, failure_class, decision_json,
                       policy_verdict, action_taken, gateway_result_json,
                       prev_hash, current_hash
                FROM audit_chain_ledger
                ORDER BY sequence_id ASC
            """)
            rows = cursor.fetchall()

        if not rows:
            return {
                "valid": True,
                "total_events": 0,
                "tampering_detected": False,
                "latest_head_hash": GENESIS_HASH,
                "history": {
                    "records_verified": 0,
                    "first_sequence_id": None,
                    "first_event_id": None,
                    "first_event_type": None,
                    "starts_at_epoch": None,
                    "starts_at": None,
                    "process_starts_recorded": 0,
                    "begins_at_current_process_start": True,
                },
                "message": "Audit chain is empty: this database holds no records at all, so there is nothing to verify yet."
            }

        expected_prev_hash = GENESIS_HASH
        last_sequence_id: Optional[int] = None

        for idx, r in enumerate(rows):
            seq_id, evt_id, trace_id, ts, m_id, p_id, evt_type, f_class, dec_json, pol_verd, act_taken, gw_json, prev_h, curr_h = r
            
            # Check 0: Strict Monotonic Sequence & Deletion Gap Detection
            if last_sequence_id is not None:
                if seq_id < last_sequence_id:
                    return {
                        "valid": False,
                        "total_events": len(rows),
                        "tampering_detected": True,
                        "broken_at_sequence": seq_id,
                        "broken_event_id": evt_id,
                        "anomaly_type": "BLOCK_SEQUENCE_REORDERED",
                        "reason": f"Non-monotonic sequence ordering at sequence {seq_id} (preceded by {last_sequence_id})"
                    }
                elif seq_id > last_sequence_id + 1 and prev_h != expected_prev_hash:
                    return {
                        "valid": False,
                        "total_events": len(rows),
                        "tampering_detected": True,
                        "broken_at_sequence": seq_id,
                        "broken_event_id": evt_id,
                        "anomaly_type": "DELETED_BLOCK_CHAIN_BROKEN",
                        "reason": f"Deleted block gap detected between sequences {last_sequence_id} and {seq_id}: Expected prev_hash {expected_prev_hash[:8]} but found {prev_h[:8]}"
                    }

            # Check 1: Prev hash continuity
            if prev_h != expected_prev_hash:
                return {
                    "valid": False,
                    "total_events": len(rows),
                    "tampering_detected": True,
                    "broken_at_sequence": seq_id,
                    "broken_event_id": evt_id,
                    "anomaly_type": "PREV_HASH_TAMPERED",
                    "reason": f"Broken chain link at sequence {seq_id}: Expected prev_hash {expected_prev_hash[:8]} but found {prev_h[:8]}"
                }

            # Check 2: Content and Timestamp integrity
            try:
                dec_obj = json.loads(dec_json)
                gw_obj = json.loads(gw_json) if gw_json else {}
            except Exception:
                return {
                    "valid": False,
                    "total_events": len(rows),
                    "tampering_detected": True,
                    "broken_at_sequence": seq_id,
                    "broken_event_id": evt_id,
                    "anomaly_type": "MALFORMED_JSON_PAYLOAD",
                    "reason": f"Corrupted JSON payload in audit block {seq_id}"
                }

            canonical_payload = {
                "event_id": evt_id,
                "trace_id": trace_id,
                "timestamp": ts,
                "merchant_id": m_id,
                "payment_id": p_id,
                "event_type": evt_type,
                "failure_class": f_class,
                "decision": dec_obj,
                "policy_verdict": pol_verd,
                "action_taken": act_taken,
                "gateway_result": gw_obj
            }
            recalculated_hash = self.compute_canonical_hash(expected_prev_hash, canonical_payload)
            if recalculated_hash != curr_h:
                return {
                    "valid": False,
                    "total_events": len(rows),
                    "tampering_detected": True,
                    "broken_at_sequence": seq_id,
                    "broken_event_id": evt_id,
                    "anomaly_type": "PAYLOAD_TAMPERED",
                    "reason": f"Payload tampered at sequence {seq_id}: Hash mismatch for event {evt_id}"
                }

            expected_prev_hash = curr_h
            last_sequence_id = seq_id

        # What this check can and cannot vouch for. A deployment whose database
        # lives on the instance's own disk starts a new chain on every deploy, so
        # "verified" over a chain that begins at this process's boot is not the
        # same statement as "verified the whole history". A merchant trusts this
        # endpoint, and a truncated history reported as plain success is worse
        # than no check at all, so the message says which one it is.
        first = rows[0]
        first_ts = first[3] if isinstance(first[3], (int, float)) else None
        boot_rows = [r for r in rows if r[6] == "deployment.boot"]
        begins_at_process_start = bool(boot_rows) and first[6] == "deployment.boot" and len(boot_rows) == 1
        history = {
            "records_verified": len(rows),
            "first_sequence_id": first[0],
            "first_event_id": first[1],
            "first_event_type": first[6],
            "starts_at_epoch": first_ts,
            "starts_at": self._ist(first_ts),
            "process_starts_recorded": len(boot_rows),
            "begins_at_current_process_start": begins_at_process_start,
        }
        if begins_at_process_start:
            message = (
                f"Verified {len(rows)} chained record(s) and found no tampering. The chain begins at "
                f"{history['starts_at']}, when the current process started: records written before that "
                "time are not in this database, and this check cannot vouch for them."
            )
        elif boot_rows:
            message = (
                f"Successfully verified {len(rows)} chained audit records with 0 tampering detected. "
                f"The chain reaches back to {history['starts_at']} across {len(boot_rows)} recorded "
                "process starts."
            )
        else:
            message = (
                f"Verified {len(rows)} chained audit records and found no tampering. The chain records no "
                "start of its own, so this check cannot say how far back it reaches."
            )
        return {
            "valid": True,
            "total_events": len(rows),
            "tampering_detected": False,
            "latest_head_hash": expected_prev_hash,
            "history": history,
            "message": message,
        }

    @staticmethod
    def _ist(epoch: Optional[float]) -> Optional[str]:
        """An epoch as the IST wall clock a person reading the ledger expects."""
        if not isinstance(epoch, (int, float)):
            return None
        return time.strftime("%d %b %Y, %I:%M:%S %p IST", time.gmtime(epoch + 5.5 * 3600))

    # What an anonymous caller may read, written as a clause rather than left to
    # the absence of a filter. A row is sandbox traffic when the ledger stamped it
    # TEST, or when it belongs to the deployment itself (a boot record) rather
    # than to a merchant. A real merchant's row fails both, so it is invisible to
    # a stranger the moment one exists, with no edit here.
    SANDBOX_ROW_SQL = (
        "(merchant_id IS NULL OR merchant_id = 'system' "
        "OR json_extract(decision_json, '$.delivery_kind') = 'TEST')"
    )

    @staticmethod
    def _row_to_event_dict(r: Tuple[Any, ...]) -> Dict[str, Any]:
        return {
            "sequence_id": r[0],
            "event_id": r[1],
            "trace_id": r[2],
            "timestamp": r[3],
            "merchant_id": r[4],
            "payment_id": r[5],
            "event_type": r[6],
            "failure_class": r[7],
            "decision": json.loads(r[8]) if r[8] else {},
            "policy_verdict": r[9],
            "action_taken": r[10],
            "gateway_result": json.loads(r[11]) if r[11] else {},
            "prev_hash": r[12],
            "current_hash": r[13],
        }

    def _query_events(
        self,
        limit: Optional[int] = 50,
        merchant_id: Optional[str] = None,
        ascending: bool = False,
        sandbox_only: bool = False,
    ) -> List[Dict[str, Any]]:
        self._init_db()
        conn = get_db_connection(self.db_path)
        order = "ASC" if ascending else "DESC"
        params: List[Any] = []
        clauses: List[str] = []
        if merchant_id:
            clauses.append("merchant_id = ?")
            params.append(merchant_id)
        if sandbox_only:
            clauses.append(self.SANDBOX_ROW_SQL)
        where_clause = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        limit_clause = ""
        if limit is not None:
            limit_clause = "LIMIT ?"
            params.append(limit)
        sql = f"""
            SELECT sequence_id, event_id, trace_id, timestamp, merchant_id,
                   payment_id, event_type, failure_class, decision_json,
                   policy_verdict, action_taken, gateway_result_json,
                   prev_hash, current_hash
            FROM audit_chain_ledger
            {where_clause}
            ORDER BY sequence_id {order}
            {limit_clause}
        """
        with closing(conn.cursor()) as cursor:
            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()
        return [self._row_to_event_dict(r) for r in rows]

    def get_events(
        self,
        limit: int = 50,
        merchant_id: Optional[str] = None,
        sandbox_only: bool = False,
    ) -> List[Dict[str, Any]]:
        return self._query_events(
            limit=limit, merchant_id=merchant_id, ascending=False, sandbox_only=sandbox_only
        )

    def get_events_ascending(
        self,
        limit: Optional[int] = None,
        merchant_id: Optional[str] = None,
        sandbox_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Returns audit ledger events ordered chronologically (ascending sequence_id)."""
        return self._query_events(
            limit=limit, merchant_id=merchant_id, ascending=True, sandbox_only=sandbox_only
        )

    def get_recent_events(
        self,
        limit: int = 50,
        merchant_id: Optional[str] = None,
        sandbox_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Alias for get_events."""
        return self.get_events(limit=limit, merchant_id=merchant_id, sandbox_only=sandbox_only)

    def get_pqc_public_key(self) -> Dict[str, Any]:
        """Returns the active PQC WOTS+ Merkle + Ed25519 hybrid public key."""
        return self._pqc_keyring.get_active_public_key()

    def get_signed_merkle_root(
        self,
        merchant_id: Optional[str] = None,
        limit: Optional[int] = None,
        sandbox_only: bool = False,
    ) -> Dict[str, Any]:
        """
        Builds a deterministic RFC 6962 Merkle tree snapshot of the persisted audit ledger
        and signs it with FIPS-205 WOTS+ Merkle + Ed25519 hybrid co-signature.
        """
        chain_status = self.verify_chain_integrity()
        events = self.get_events_ascending(limit=limit, merchant_id=merchant_id, sandbox_only=sandbox_only)
        if merchant_id is None:
            head_hash = chain_status.get("latest_head_hash", GENESIS_HASH)
        else:
            head_hash = events[-1]["current_hash"] if events else GENESIS_HASH
        snapshot = build_merkle_root_snapshot(
            events=events,
            merchant_id=merchant_id,
            latest_head_hash=head_hash,
            ledger_valid=bool(chain_status.get("valid", False)),
        )
        return self._pqc_keyring.sign_snapshot(snapshot)

    def verify_signed_merkle_root(
        self,
        signed_bundle: Dict[str, Any],
        trusted_public_key: Optional[Dict[str, Any]] = None,
        pin_to_ledger_keys: bool = False,
    ) -> Dict[str, Any]:
        """
        Verifies a signed Merkle root snapshot bundle cryptographically.
        Pins against known ledger public keys when key_id matches or pin_to_ledger_keys=True.
        """
        effective_trusted = trusted_public_key
        if effective_trusted is None and isinstance(signed_bundle, dict):
            pk_obj = signed_bundle.get("public_key")
            key_id = pk_obj.get("key_id") if isinstance(pk_obj, dict) else None
            known_pk = (
                self._pqc_keyring.get_trusted_public_key(key_id)
                if isinstance(key_id, str)
                else None
            )
            if pin_to_ledger_keys:
                if known_pk is None:
                    return {
                        "valid": False,
                        "is_valid": False,
                        "wots_valid": False,
                        "checksum_valid": False,
                        "merkle_auth_valid": False,
                        "ed25519_valid": False,
                        "trusted_key_matched": False,
                        "tampering_detected": True,
                        "failure_reason": f"Untrusted or unknown ledger PQC key_id: {key_id}",
                        "failure_reasons": [f"Untrusted or unknown ledger PQC key_id: {key_id}"],
                        "key_id": key_id,
                    }
                effective_trusted = known_pk
            elif known_pk is not None:
                effective_trusted = known_pk
        return verify_signed_merkle_root_snapshot(
            signed_bundle,
            trusted_public_key=effective_trusted,
        )

audit_store = CryptographicAuditLedger()

