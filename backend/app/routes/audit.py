import time
import uuid
from typing import Any, Dict, Optional
from fastapi import Body, Query, APIRouter, Request
from backend.app.audit_store import audit_store
from backend.app.services.auth_service import AuthenticationService as auth_service

router = APIRouter()

@router.get("/api/v1/audit/verify", tags=["Cryptographic Audit Ledger"], summary="Verify SHA-256 Hash Chain Integrity")
async def verify_audit_chain(request: Request):
    """Cryptographic hash chain verification endpoint."""
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    verification = audit_store.verify_chain_integrity()
    return {
        "success": True,
        "data": verification,
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/audit/events", tags=["Cryptographic Audit Ledger"], summary="Fetch Sequenced Audit Blocks")
async def get_audit_ledger(request: Request, limit: int = Query(50, ge=1, le=500), merchant_id: Optional[str] = None):
    scoped_merchant, sandbox_only = auth_service.ledger_scope_optional(
        request, requested_merchant_id=merchant_id
    )
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}") if request else f"tr_{uuid.uuid4().hex[:12]}"
    events = audit_store.get_events(
        limit=limit, merchant_id=scoped_merchant, sandbox_only=sandbox_only
    )
    return {
        "success": True,
        "data": {
            "total_returned": len(events),
            "view": "sandbox" if sandbox_only else "merchant",
            "view_note": (
                "No key was presented, so this is the sandbox view: rows the ledger "
                "stamped TEST and the deployment's own boot records. A merchant's "
                "rows are readable only with that merchant's key."
            ) if sandbox_only else None,
            "events": events
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }


@router.get(
    "/api/v1/audit/merkle-root/signed",
    tags=["Cryptographic Audit Ledger"],
    summary="Fetch PQC WOTS+ Merkle & Ed25519 Hybrid Signed Audit Root Snapshot",
)
async def get_signed_audit_merkle_root(
    request: Request,
    merchant_id: Optional[str] = None,
    limit: Optional[int] = Query(None, ge=1, le=50000),
):
    """Generates and signs an RFC 6962 audit Merkle root snapshot using FIPS-205 WOTS+ Merkle + Ed25519."""
    scoped_merchant, sandbox_only = auth_service.ledger_scope_optional(
        request, requested_merchant_id=merchant_id
    )
    trace_id = (
        getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
        if request
        else f"tr_{uuid.uuid4().hex[:12]}"
    )
    signed_snapshot = audit_store.get_signed_merkle_root(
        merchant_id=scoped_merchant,
        limit=limit,
        sandbox_only=sandbox_only,
    )
    return {
        "success": True,
        "data": signed_snapshot,
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.post(
    "/api/v1/audit/merkle-root/verify",
    tags=["Cryptographic Audit Ledger"],
    summary="Verify Hybrid PQC WOTS+ Merkle & Ed25519 Signed Audit Root Snapshot",
)
async def verify_signed_audit_merkle_root(
    request: Request,
    payload: Dict[str, Any] = Body(...),
):
    """Cryptographically verifies a Phase 2 hybrid WOTS+ Merkle + Ed25519 signed root snapshot."""
    trace_id = (
        getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
        if request
        else f"tr_{uuid.uuid4().hex[:12]}"
    )
    if isinstance(payload.get("signed_snapshot"), dict):
        bundle = payload["signed_snapshot"]
    elif (
        "snapshot" not in payload
        and "message" not in payload
        and isinstance(payload.get("data"), dict)
    ):
        bundle = payload["data"]
    else:
        bundle = payload

    has_trusted_key = "trusted_public_key" in payload and payload["trusted_public_key"] is not None
    trusted_public_key = payload["trusted_public_key"] if has_trusted_key else None
    pin_to_ledger = bool(payload.get("pin_to_ledger", False))

    verification = audit_store.verify_signed_merkle_root(
        bundle,
        trusted_public_key=trusted_public_key,
        pin_to_ledger_keys=pin_to_ledger,
    )
    return {
        "success": True,
        "data": verification,
        "trace_id": trace_id,
        "timestamp": time.time(),
    }
