"""Self-serve merchant registration: an API key and a webhook secret per merchant.

Before this, a merchant existed only if someone edited an environment variable:
`MERCHANT_TENANT_KEYS` for API keys and `MERCHANT_WEBHOOK_SECRETS` for signing
secrets. A stranger could not onboard themselves, so the only merchants the
product could ever have were the ones an operator typed in by hand.

This registry stores both in the same SQLite database as the ledger:

  * the API key is stored only as a SHA-256 hash, and is shown to the merchant
    once, at registration, because that is the only time it can be shown;
  * the webhook secret is stored as issued, because it has to be recomputed to
    verify each delivery's HMAC.

Both are looked up on every request that needs them, so a merchant registered
after the process started works without a restart.
"""

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from typing import Any, Dict, List, Optional

from backend.app.config import settings

API_KEY_PREFIX = "omk_"      # OmniRevive merchant key
WEBHOOK_SECRET_PREFIX = "whsec_"


def _db_path() -> str:
    return str(settings.DATABASE_PATH)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


class MerchantRegistry:
    def __init__(self) -> None:
        self._ready = False

    def ensure_schema(self) -> None:
        if self._ready:
            return
        with closing(_connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS merchants (
                    merchant_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    api_key_hash TEXT NOT NULL UNIQUE,
                    webhook_secret TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    is_test INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            # A table created before this column existed still needs it: CREATE
            # TABLE IF NOT EXISTS would silently leave the old shape in place.
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(merchants)").fetchall()}
            if "is_test" not in columns:
                conn.execute("ALTER TABLE merchants ADD COLUMN is_test INTEGER NOT NULL DEFAULT 1")
            conn.commit()
        self._ready = True

    def is_test_merchant(self, merchant_id: Optional[str]) -> bool:
        """Whether this merchant's traffic is a test delivery rather than a real business.

        A merchant registered through the product is a test merchant until it is
        deliberately marked otherwise, because a self-serve signup is not a
        business that has connected a live gateway. The distinction travels to
        the ledger and to the counters, so a test delivery can never be read as
        a recovery.
        """
        if not merchant_id:
            return False
        self.ensure_schema()
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT is_test FROM merchants WHERE merchant_id = ?", (merchant_id,)
            ).fetchone()
        if row is None:
            return False
        return bool(row["is_test"])

    def register(self, name: str, email: str) -> Dict[str, Any]:
        """Issue a merchant id, an API key and a webhook secret. The key is shown once."""
        self.ensure_schema()
        merchant_id = f"merch_{uuid.uuid4().hex[:16]}"
        api_key = API_KEY_PREFIX + secrets.token_urlsafe(32)
        webhook_secret = WEBHOOK_SECRET_PREFIX + secrets.token_urlsafe(32)
        with closing(_connect()) as conn:
            conn.execute(
                "INSERT INTO merchants (merchant_id, name, email, api_key_hash, webhook_secret, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (merchant_id, name, email, _hash_key(api_key), webhook_secret, time.time()),
            )
            conn.commit()
        return {
            "merchant_id": merchant_id,
            "is_test_merchant": True,
            "api_key": api_key,
            "webhook_secret": webhook_secret,
            "created_at": time.time(),
        }

    def merchant_for_api_key(self, api_key: Optional[str]) -> Optional[str]:
        """The merchant a presented API key belongs to, or None."""
        if not api_key:
            return None
        self.ensure_schema()
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT merchant_id FROM merchants WHERE api_key_hash = ? AND status = 'active'",
                (_hash_key(api_key),),
            ).fetchone()
        return row["merchant_id"] if row else None

    def signing_secrets(self) -> List[Dict[str, str]]:
        """Every active merchant's id and webhook secret, for verifying a delivery."""
        self.ensure_schema()
        with closing(_connect()) as conn:
            rows = conn.execute(
                "SELECT merchant_id, webhook_secret FROM merchants WHERE status = 'active'"
            ).fetchall()
        return [{"merchant_id": r["merchant_id"], "webhook_secret": r["webhook_secret"]} for r in rows]

    def merchant_for_signature(self, raw_payload: bytes, signature: Optional[str]) -> Optional[str]:
        """The merchant whose own secret signed this delivery, or None.

        Constant-time comparison per merchant, so a wrong signature learns
        nothing about which merchant it was close to.
        """
        if not signature:
            return None
        supplied = signature.encode("utf-8")
        for entry in self.signing_secrets():
            expected = hmac.new(
                entry["webhook_secret"].encode("utf-8"), raw_payload, hashlib.sha256
            ).hexdigest().encode("utf-8")
            if hmac.compare_digest(expected, supplied):
                return entry["merchant_id"]
        return None

    def set_test_flag(self, merchant_id: str, is_test: bool) -> bool:
        """Mark a merchant's traffic as test or live. Returns whether a row changed."""
        self.ensure_schema()
        with closing(_connect()) as conn:
            cur = conn.execute(
                "UPDATE merchants SET is_test = ? WHERE merchant_id = ?",
                (1 if is_test else 0, merchant_id),
            )
            conn.commit()
        return cur.rowcount > 0

    def get(self, merchant_id: str) -> Optional[Dict[str, Any]]:
        self.ensure_schema()
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT merchant_id, name, email, created_at, status, is_test FROM merchants WHERE merchant_id = ?",
                (merchant_id,),
            ).fetchone()
        return dict(row) if row else None


merchant_registry = MerchantRegistry()
