import os
import hashlib
import hmac
import json
import uuid
import time
import urllib.parse
from typing import Dict, Any, Optional, List
from fastapi import Query, APIRouter, HTTPException, Header, Request, BackgroundTasks, status, UploadFile, File
from pydantic import BaseModel, Field, ConfigDict, ValidationError

from backend.app.config import settings
from backend.app.schemas import BulkRecoveryItem
from backend.app.audit_store import audit_store
from backend.app.security import verify_razorpay_signature, resolve_webhook_merchant_identity, idempotency_store
from backend.app.token_lifecycle import card_token_manager
from backend.app.bulk_processor import bulk_processor
from backend.app.services.recovery_execution_service import execute_recovery_pipeline
from backend.app.services.telemetry_service import (
    log_system_event,
    IDEMPOTENCY_COLLISIONS_TOTAL,
    PAYMENT_CONFIRMED_RECOVERED_GMV_INR,
    SETTLEMENT_CONFIRMED_GMV_INR,
    record_idempotency_collision,
    record_payment_confirmed,
    record_settlement_confirmed,
)
from backend.app.services.auth_service import AuthenticationService as auth_service

router = APIRouter(tags=["Fast-Loop Recovery Engine"])

class SimulatedFailureRequest(BaseModel):
    payment_id: str = Field(default="pay_9A12BC34DE")
    amount: float = Field(default=2499.0, gt=0.0)
    error_code: str = Field(default="GATEWAY_ERROR")
    error_description: str = Field(default="Bank gateway timeout on HDFC node")
    customer_phone: str = Field(default="+919876543210")
    customer_email: str = Field(default="customer@example.com")
    attempt_count: int = Field(default=1)

class UpiQrRequest(BaseModel):
    payment_id: str = Field(default="pay_mock_upi_101")
    amount: float = Field(default=2499.0)
    merchant_vpa: str = Field(default="omnirevive.merchant@razorpay")
    merchant_name: str = Field(default="Razorpay Merchant")
    transaction_note: str = Field(default="Invoice Recovery")

class InspectTokenRequest(BaseModel):
    token_id: str = Field(default="tok_visa_vts_8829")
    error_code: Optional[str] = Field(default=None)
    state: Optional[str] = Field(default=None)
    card_network: Optional[str] = Field(default="VISA_VTS")
    network: Optional[str] = Field(default=None)
    last_four: str = Field(default="4321")

class BulkJsonRequest(BaseModel):
    merchant_id: str = Field(default="merch_enterprise_default")
    items: List[BulkRecoveryItem]


class RazorpayWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    event: str = Field(default="payment.failed", min_length=1, max_length=128)
    id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)


@router.post("/api/v1/webhooks/razorpay", status_code=status.HTTP_202_ACCEPTED, summary="Razorpay Webhook Ingestion & Recovery Dispatch")
async def razorpay_webhook_receiver(
    request: Request,
    background_tasks: BackgroundTasks,
    x_razorpay_signature: Optional[str] = Header(None),
    x_razorpay_event_time: Optional[int] = Header(None),
    x_merchant_id: Optional[str] = Header(None),
):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    content_length = request.headers.get("Content-Length")
    if content_length and content_length.isdigit() and int(content_length) > settings.MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Webhook payload exceeds maximum allowed size.")

    raw_body = await request.body()
    if len(raw_body) > settings.MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Webhook payload exceeds maximum allowed size.")

    # 1. Optional API credential verification (if provided, binds tenant scope in request.state)
    if auth_service.extract_token_or_key(request):
        auth_service.verify_request_auth(request)
    token_merchant = getattr(request.state, "authorized_merchant_id", None)

    # 2. Cryptographic HMAC Verification + Replay Window + Per-Merchant Signing Secret Resolution
    require_ts = (not settings.SAFE_DEMO_MODE) or settings.WEBHOOK_REQUIRE_TIMESTAMP
    sig_valid, sig_merchant, auth_source = resolve_webhook_merchant_identity(
        raw_body,
        x_razorpay_signature,
        timestamp=x_razorpay_event_time,
        require_timestamp=require_ts,
    )
    if not sig_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid cryptographic HMAC signature, or expired replay window."
        )

    try:
        validated_hook = RazorpayWebhookPayload.model_validate_json(raw_body.decode("utf-8"))
    except ValidationError as ve:
        raise HTTPException(status_code=422, detail=f"Webhook payload schema invalid: {ve.errors()}")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON webhook payload."
        )

    event_type = validated_hook.event
    payment_entity = validated_hook.payload.get("payment", {}).get("entity", {})
    if not isinstance(payment_entity, dict):
        raise HTTPException(status_code=422, detail="payload.payment.entity must be a JSON object.")
    payment_id = payment_entity.get("id") or validated_hook.id or f"pay_{uuid.uuid4().hex[:8]}"

    notes = payment_entity.get("notes") if isinstance(payment_entity.get("notes"), dict) else {}
    claimed_note_merchant = str(notes["merchant_id"]) if notes.get("merchant_id") else None

    # 3. Resolve Tenant Identity ONLY from verified cryptographic bindings (never trust unsigned X-Merchant-Id)
    if sig_merchant:
        if x_merchant_id and x_merchant_id != sig_merchant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unsigned X-Merchant-Id conflicts with cryptographic webhook signing key identity."
            )
        if claimed_note_merchant and claimed_note_merchant != sig_merchant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Payload merchant_id conflicts with cryptographic webhook signing key identity."
            )
        merchant_id = sig_merchant
        tenant_binding_source = auth_source
    elif token_merchant:
        if x_merchant_id and x_merchant_id != token_merchant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unsigned X-Merchant-Id conflicts with verified merchant API credential."
            )
        if claimed_note_merchant and claimed_note_merchant != token_merchant:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Payload merchant_id conflicts with verified merchant API credential."
            )
        merchant_id = token_merchant
        tenant_binding_source = "verified_merchant_token"
    else:
        if x_merchant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unsigned X-Merchant-Id header rejected: configure MERCHANT_WEBHOOK_SECRETS or verified merchant credential."
            )
        merchant_id = "default_merchant"
        tenant_binding_source = auth_source

    payload_hash = hashlib.sha256(raw_body).hexdigest()
    event_key_prefix = "wh_cap" if event_type == "payment.captured" else ("wh_set" if event_type in ("payment.settled", "settlement.processed") else "wh")
    idempotency_key = f"{event_key_prefix}_{payment_id}"

    # 4. Tenant-Scoped Atomic Idempotency Claim
    acquired = idempotency_store.acquire_lock(key=idempotency_key, payload_hash=payload_hash, merchant_id=merchant_id)
    if not acquired:
        IDEMPOTENCY_COLLISIONS_TOTAL.inc()
        record_idempotency_collision()
        return {
            "success": True,
            "data": {
                "status": "ignored_duplicate",
                "message": "Duplicate event delivery safely ignored by atomic distributed mutex.",
                "payment_id": payment_id,
                "merchant_id": merchant_id,
                "tenant_binding_source": tenant_binding_source,
            },
            "trace_id": trace_id,
            "timestamp": time.time()
        }

    amount = float(payment_entity.get("amount", 0)) / 100.0 if payment_entity.get("amount") else 2499.0

    # A delivery from a merchant that registered itself is a test delivery until
    # that merchant is deliberately marked otherwise. The distinction is written
    # to the ledger and kept out of the real counters, so a test capture can
    # never be read as a recovery.
    try:
        from backend.app.services.merchant_registry import merchant_registry

        is_test_delivery = merchant_registry.is_test_merchant(merchant_id)
    except Exception:
        is_test_delivery = False
    delivery_kind = "TEST" if is_test_delivery else "REAL"

    # Handle confirmed payment capture and settlement distinctly from recovery initiation
    if event_type == "payment.captured":
        PAYMENT_CONFIRMED_RECOVERED_GMV_INR.inc(amount)
        record_payment_confirmed(amount, is_test=is_test_delivery)
        audit_commit = audit_store.record_event(
            trace_id=trace_id,
            merchant_id=merchant_id,
            payment_id=payment_id,
            event_type="payment.captured",
            failure_class="NONE",
            decision={
                "recovery_stage": "PAYMENT_CONFIRMED",
                "tenant_binding_source": tenant_binding_source,
                "delivery_kind": delivery_kind,
            },
            policy_verdict="CONFIRMED",
            action_taken="RECORD_PAYMENT_CONFIRMED",
            gateway_result={"amount_inr": amount, "status": "captured"},
        )
        idempotency_store.mark_completed(
            key=idempotency_key,
            result_payload={"status": "payment_confirmed", "amount_inr": amount, "audit_event_id": audit_commit["event_id"]},
            merchant_id=merchant_id,
        )
        return {
            "success": True,
            "data": {
                "status": "payment_confirmed",
                "payment_id": payment_id,
                "merchant_id": merchant_id,
                "tenant_binding_source": tenant_binding_source,
                "event": event_type,
                "delivery_kind": delivery_kind,
                "payment_confirmed_recovered_gmv_inr": round(amount, 2),
                "settlement_confirmed_gmv_inr": 0.0,
                "audit_event_id": audit_commit["event_id"],
            },
            "trace_id": trace_id,
            "timestamp": time.time(),
        }

    if event_type in ("payment.settled", "settlement.processed"):
        SETTLEMENT_CONFIRMED_GMV_INR.inc(amount)
        record_settlement_confirmed(amount)
        audit_commit = audit_store.record_event(
            trace_id=trace_id,
            merchant_id=merchant_id,
            payment_id=payment_id,
            event_type=event_type,
            failure_class="NONE",
            decision={"recovery_stage": "SETTLEMENT_CONFIRMED", "tenant_binding_source": tenant_binding_source},
            policy_verdict="CONFIRMED",
            action_taken="RECORD_SETTLEMENT_CONFIRMED",
            gateway_result={"amount_inr": amount, "status": "settled"},
        )
        idempotency_store.mark_completed(
            key=idempotency_key,
            result_payload={"status": "settlement_confirmed", "amount_inr": amount, "audit_event_id": audit_commit["event_id"]},
            merchant_id=merchant_id,
        )
        return {
            "success": True,
            "data": {
                "status": "settlement_confirmed",
                "payment_id": payment_id,
                "merchant_id": merchant_id,
                "tenant_binding_source": tenant_binding_source,
                "event": event_type,
                "settlement_confirmed_gmv_inr": round(amount, 2),
                "audit_event_id": audit_commit["event_id"],
            },
            "trace_id": trace_id,
            "timestamp": time.time(),
        }

    # Extract parameters for async failed-payment recovery initiation
    error_code = payment_entity.get("error_code", "GATEWAY_ERROR")
    error_desc = payment_entity.get("error_description", "Bank gateway failure")
    customer_phone = payment_entity.get("contact", "+919876543210")
    customer_email = payment_entity.get("email", "customer@example.com")
    attempt_count = notes.get("attempt_count", 1)
    safe_notes = {k: v for k, v in notes.items() if k != "merchant_id"}
    exec_meta = {
        **safe_notes,
        "merchant_id": merchant_id,
        "tenant_binding_source": tenant_binding_source,
        "claimed_note_merchant_id": claimed_note_merchant,
        "webhook_idempotency_key": idempotency_key,
        # The failure carries the same TEST/REAL stamp as a capture, so a test
        # merchant's initiated count never lands in the real numbers.
        "delivery_kind": delivery_kind,
    }

    # Execute recovery asynchronously
    background_tasks.add_task(
        execute_recovery_pipeline,
        trace_id, payment_id, amount, error_code, error_desc,
        customer_phone, customer_email, attempt_count, exec_meta
    )

    return {
        "success": True,
        "data": {
            "status": "accepted_for_recovery",
            "payment_id": payment_id,
            "merchant_id": merchant_id,
            "tenant_binding_source": tenant_binding_source,
            "event": event_type,
            "recovery_initiated_gmv_inr": round(amount, 2),
            "payment_confirmed_recovered_gmv_inr": 0.0,
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }


def _public_base_url(request: Request) -> str:
    """The URL a gateway should call, as a browser or gateway would reach it.

    Behind Render's proxy the app sees http on the internal socket, and Razorpay
    requires an https endpoint, so the forwarded protocol decides the scheme.
    """
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    scheme = forwarded_proto or request.url.scheme
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    return f"{scheme}://{host}"


class MerchantRegistrationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)


@router.post("/api/v1/merchants/register", status_code=status.HTTP_201_CREATED, summary="Register a Merchant and Issue Credentials")
async def register_merchant(req: MerchantRegistrationRequest, request: Request):
    """Issue a merchant id, an API key and a webhook secret.

    The API key is shown here once and stored only as a hash. The webhook
    secret is what Razorpay signs deliveries with; the endpoint verifies each
    delivery against that merchant's own secret and refuses anything else.
    """
    from backend.app.services.merchant_registry import merchant_registry

    if "@" not in req.email:
        raise HTTPException(status_code=422, detail="A valid email address is required.")
    issued = merchant_registry.register(name=req.name.strip(), email=req.email.strip())
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    return {
        "success": True,
        "data": {
            **issued,
            "webhook_url": _public_base_url(request) + "/api/v1/webhooks/razorpay",
            "show_key_once": True,
        },
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.get("/api/v1/merchants/me/deliveries", summary="A Merchant's Recent Deliveries")
async def merchant_own_deliveries(request: Request, limit: int = 20):
    """The merchant's own recent ledger rows: what arrived, what was decided.

    Counts answer "how many"; a business asking "did my webhook land" needs the
    individual rows, with the time each one was recorded.
    """
    from backend.app.audit_store import audit_store

    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    merchant_id = auth_service.resolve_tenant_scope(request)
    if not merchant_id:
        raise HTTPException(status_code=403, detail="A merchant key is required to read deliveries.")
    limit = max(1, min(int(limit), 100))

    events = audit_store.get_events(limit=limit, merchant_id=merchant_id)
    rows = []
    for event in events:
        decision = event.get("decision")
        if isinstance(decision, str):
            try:
                decision = json.loads(decision)
            except Exception:
                decision = {}
        ts = event.get("timestamp")
        rows.append(
            {
                "recorded_at": time.strftime("%d %b %Y, %I:%M:%S %p IST", time.gmtime(ts + 5.5 * 3600)) if isinstance(ts, (int, float)) else None,
                "event_type": event.get("event_type"),
                "payment_id": event.get("payment_id"),
                "action_taken": event.get("action_taken"),
                "policy_verdict": event.get("policy_verdict"),
                "delivery_kind": (decision or {}).get("delivery_kind"),
            }
        )
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    return {
        "success": True,
        "data": {"merchant_id": merchant_id, "count": len(rows), "deliveries": rows},
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.get("/api/v1/merchants/me/retries", summary="A Merchant's Own Scheduled Retries")
async def merchant_own_retries(request: Request, limit: int = 50):
    """The recoveries queued for this merchant, and what happened to each.

    A merchant that connects a test payment sees a decision and then nothing
    until the retry fires. This is the missing view: what is queued, when it is
    due, and the outcome once it has run - including the reason it did not run.
    """
    from backend.app.services.retry_scheduler import retry_scheduler

    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    merchant_id = auth_service.resolve_tenant_scope(request)
    if not merchant_id:
        raise HTTPException(status_code=403, detail="A merchant key is required to read scheduled retries.")
    limit = max(1, min(int(limit), 200))

    rows = []
    for row in retry_scheduler.list_for_merchant(merchant_id, limit=limit):
        due = row.get("due_epoch")
        executed = row.get("executed_at")
        rows.append(
            {
                "retry_id": row.get("retry_id"),
                "payment_id": row.get("payment_id"),
                "amount_inr": round(float(row.get("amount") or 0.0), 2),
                "attempt_count": row.get("attempt_count"),
                "strategy": row.get("strategy"),
                "status": row.get("status"),
                "delivery_kind": row.get("delivery_kind"),
                "due_at": time.strftime("%d %b %Y, %I:%M:%S %p IST", time.gmtime(due + 5.5 * 3600)) if isinstance(due, (int, float)) else None,
                "executed_at": time.strftime("%d %b %Y, %I:%M:%S %p IST", time.gmtime(executed + 5.5 * 3600)) if isinstance(executed, (int, float)) else None,
                "gateway_status": row.get("gateway_status"),
                "last_error": row.get("last_error"),
            }
        )
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    return {
        "success": True,
        "data": {
            "merchant_id": merchant_id,
            "count": len(rows),
            "pending_count": retry_scheduler.pending_count(merchant_id),
            "retries": rows,
        },
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.get("/api/v1/merchants/me/summary", summary="A Merchant's Own Counts")
async def merchant_own_summary(request: Request):
    """What this merchant's own traffic did, counted from its ledger rows.

    A merchant that has just registered should not have to read the deployment's
    global counters, which include everyone else's traffic, to find out whether
    its own webhook landed.
    """
    from backend.app.audit_store import audit_store

    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    merchant_id = auth_service.resolve_tenant_scope(request)
    if not merchant_id:
        raise HTTPException(status_code=403, detail="A merchant key is required to read a merchant summary.")

    events = audit_store.get_events(limit=5000, merchant_id=merchant_id)
    initiated = confirmed = test_initiated = test_confirmed = 0
    confirmed_gmv = 0.0
    earliest = None
    for event in events:
        ts = event.get("timestamp")
        if isinstance(ts, (int, float)) and (earliest is None or ts < earliest):
            earliest = float(ts)
        decision = event.get("decision")
        if isinstance(decision, str):
            try:
                decision = json.loads(decision)
            except Exception:
                decision = {}
        is_test = str((decision or {}).get("delivery_kind", "")).upper() == "TEST"
        gateway_result = event.get("gateway_result")
        if isinstance(gateway_result, str):
            try:
                gateway_result = json.loads(gateway_result)
            except Exception:
                gateway_result = {}
        amount = float((gateway_result or {}).get("amount_inr") or (decision or {}).get("amount") or 0.0)
        if event.get("event_type") == "payment.failed":
            if is_test:
                test_initiated += 1
            else:
                initiated += 1
        elif event.get("event_type") == "payment.captured":
            if is_test:
                test_confirmed += 1
            else:
                confirmed += 1
                confirmed_gmv += amount

    rate = round((confirmed / initiated) * 100.0, 2) if initiated else None
    try:
        from backend.app.services.retry_scheduler import retry_scheduler

        pending_retries = retry_scheduler.pending_count(merchant_id)
    except Exception:  # a queue read must not break the summary
        pending_retries = None
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    return {
        "success": True,
        "data": {
            "merchant_id": merchant_id,
            "counted_since": earliest,
            "ledger_rows": len(events),
            "recovery_initiated_count": initiated,
            "payment_confirmed_count": confirmed,
            "payment_confirmed_recovered_gmv_inr": round(confirmed_gmv, 2),
            "confirmed_recovery_rate_pct": rate,
            "test_traffic": {
                "recoveries_initiated": test_initiated,
                "confirmed": test_confirmed,
            },
            "pending_retries": pending_retries,
        },
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.post("/api/v1/merchants/{merchant_id}/activate", summary="Mark a Merchant's Traffic as Live")
async def activate_merchant(merchant_id: str, request: Request):
    """Switch a merchant from test traffic to live traffic.

    A self-serve signup is test traffic, because a signup is not a business with
    a gateway behind it. Only an operator holding the CFO credential can make a
    merchant's deliveries count as real recoveries, so nobody can promote
    themselves into the real numbers.
    """
    from backend.app.services.merchant_registry import merchant_registry

    auth_service.verify_request_auth(request, required_role="Role::CFO")
    # Demo mode lets a browser call many routes without a credential. Promoting
    # a merchant into the real numbers must never be one of them: a synthetic
    # capture that counts as a real recovery is worse than a zero. The operator
    # key has to be presented explicitly.
    supplied = auth_service.extract_token_or_key(request)
    operator_key = str(getattr(settings, "CFO_AUTH_KEY", "") or "")
    if not supplied or not operator_key or not hmac.compare_digest(supplied.encode("utf-8"), operator_key.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator CFO credential required to promote a merchant to live traffic.",
        )
    if not merchant_registry.set_test_flag(merchant_id, False):
        raise HTTPException(status_code=404, detail=f"No merchant {merchant_id}")
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    return {
        "success": True,
        "data": {"merchant_id": merchant_id, "is_test_merchant": False},
        "trace_id": trace_id,
        "timestamp": time.time(),
    }


@router.post("/api/v1/simulate/failure", summary="Simulate Failed Transaction Recovery")
async def simulate_failure_endpoint(req: SimulatedFailureRequest, request: Request):
    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    bound_tenant = auth_service.resolve_authorized_tenant(request)
    # Nothing this endpoint creates arrived from a gateway: it is the product's
    # own simulator, so its traffic is test traffic whatever merchant it lands
    # under. Without this an anonymous POST moved the real initiated count.
    meta = {"delivery_kind": "TEST"}
    if bound_tenant:
        meta["merchant_id"] = bound_tenant
    result = await execute_recovery_pipeline(
        trace_id=trace_id,
        payment_id=req.payment_id,
        amount=req.amount,
        error_code=req.error_code,
        error_description=req.error_description,
        customer_phone=req.customer_phone,
        customer_email=req.customer_email,
        attempt_count=req.attempt_count,
        metadata=meta,
    )
    return {
        "success": True,
        "data": result,
        "trace_id": trace_id,
        "timestamp": time.time()
    }


@router.post("/api/v1/recovery/upi-qr", summary="Generate UPI Intent Deep Links & SVG QR")
async def generate_upi_recovery_qr(req: UpiQrRequest, request: Request):
    """
    Generates standard Indian UPI Intent links (GPay, PhonePe, Paytm) that open the payment app.
    """
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    clean_amount = f"{req.amount:.2f}"
    
    # Standard UPI URI Specification
    upi_uri = (
        f"upi://pay?pa={req.merchant_vpa}"
        f"&pn={urllib.parse.quote(req.merchant_name)}"
        f"&am={clean_amount}"
        f"&tr={req.payment_id}"
        f"&cu=INR"
        f"&tn={urllib.parse.quote(req.transaction_note)}"
    )
    
    # Intent URLs for specific UPI Apps
    app_intents = {
        "gpay": f"gpay://upi/pay?data={urllib.parse.quote(upi_uri)}",
        "phonepe": f"phonepe://pay?data={urllib.parse.quote(upi_uri)}",
        "paytm": f"paytmmp://upi/pay?data={urllib.parse.quote(upi_uri)}",
        "generic_upi": upi_uri
    }
    
    # No QR image is generated here. The SVG that used to sit in this response
    # drew three finder squares and a logo by hand and encoded nothing, so a
    # phone could not scan it. The intent links above are real and open the
    # payment app directly; a QR belongs in a renderer that can produce a
    # scannable symbol.
    return {
        "success": True,
        "data": {
            "payment_id": req.payment_id,
            "amount": req.amount,
            "currency": "INR",
            "upi_uri": upi_uri,
            "app_intents": app_intents,
            "merchant_vpa": req.merchant_vpa
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }


@router.post("/api/v1/recovery/card-token/inspect", summary="Inspect Card Network Token Failure & Remediate")
async def inspect_card_token_failure(req: InspectTokenRequest, request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    err_code = req.error_code or req.state or "CRYPTOGRAM_EXPIRED"
    raw_net = (req.network or req.card_network or "VISA_VTS").upper()
    if "VISA" in raw_net:
        net = "VISA_VTS"
    elif "MASTER" in raw_net:
        net = "MASTERCARD_MDES"
    elif "RUPAY" in raw_net:
        net = "RUPAY_TOKEN"
    else:
        net = "VISA_VTS"

    record = card_token_manager.inspect_token_error(
        token_id=req.token_id,
        error_code=err_code,
        card_network=net, # type: ignore
        last_four=req.last_four
    )

    data = record.model_dump()
    data["recommended_remediation"] = record.remediation_action
    data["can_auto_retry"] = record.retry_allowed_on_token
    data["step_up_2fa_required"] = record.remediation_action == "STEP_UP_2FA_CONSENT"
    data["customer_outreach_action"] = "DISPATCH_TOKEN_UPDATE_LINK" if record.retry_allowed_on_token else "TRIGGER_WHATSAPP_RECOVERY"
    data["remediation_description"] = record.revocation_reason or "Stored card network token inspected."

    return {
        "success": True,
        "data": data,
        "trace_id": trace_id,
        "timestamp": time.time()
    }


@router.post("/api/v1/recovery/batch-upload", summary="Upload & Process Bulk Failed Payment CSV Batch")
async def upload_bulk_recovery_csv(
    request: Request,
    file: UploadFile = File(...),
    merchant_id: str = "merch_enterprise_default"
):
    """
    Ingests an enterprise CSV file of failed transactions, runs sub-millisecond vector
    diagnosis, computes dynamic Weibull recovery hazard curves, checks policy constraints,
    and commits audit hash-chains for the entire batch.
    """
    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}") if request else f"tr_{uuid.uuid4().hex[:12]}"
    
    # Enforce strict 10MB buffer limit to prevent memory exhaustion
    MAX_CSV_BYTES = 10 * 1024 * 1024
    content_bytes = await file.read(MAX_CSV_BYTES + 1)
    if len(content_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Uploaded CSV file exceeds 10MB limit."
        )
    csv_str = content_bytes.decode("utf-8", errors="replace")
    
    items = bulk_processor.parse_csv(csv_str)
    if not items:
        raise HTTPException(status_code=400, detail="CSV contained no valid transaction records or invalid header formatting.")
    
    batch_res = bulk_processor.process_batch(items, merchant_id=merchant_id)
    log_system_event("INFO", "BulkProcessor", f"Batch {batch_res.batch_id} processed {batch_res.total_processed} items with {batch_res.recovery_rate_pct}% recovery rate", trace_id=trace_id)
    
    return {
        "success": True,
        "data": batch_res.model_dump(),
        "trace_id": trace_id,
        "timestamp": time.time()
    }


@router.post("/api/v1/recovery/batch-json", summary="Process Bulk Failed Payment JSON Array")
async def process_bulk_recovery_json(req: BulkJsonRequest, request: Request):
    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    if not req.items:
        raise HTTPException(status_code=400, detail="items array must not be empty.")
    
    batch_res = bulk_processor.process_batch(req.items, merchant_id=req.merchant_id)
    return {
        "success": True,
        "data": batch_res.model_dump(),
        "trace_id": trace_id,
        "timestamp": time.time()
    }


class CausalUpliftRequest(BaseModel):
    amount_inr: float = Field(default=3500.0, description="Transaction amount in INR")
    failure_class: str = Field(default="USER_DROPOUT", description="Classified error category")
    attempt_count: int = Field(default=1, description="Number of previous attempts")
    bank_issuer: Optional[str] = Field(default="HDFC", description="Issuing bank")
    customer_intent_score: Optional[float] = Field(default=0.75, description="Prior customer intent score")

class ConformalPredictRequest(BaseModel):
    predicted_median_seconds: float = Field(default=45.0, description="Point estimate of recovery window")
    bank_issuer: Optional[str] = Field(default="HDFC", description="Issuing bank")
    failure_class: Optional[str] = Field(default="TRANSIENT_GATEWAY", description="Failure category")
    confidence_level: Optional[float] = Field(default=0.90, description="Target coverage confidence (e.g., 0.90, 0.95)")


@router.post("/api/v1/recovery/causal-uplift", summary="Causal Uplift & Optimal Intervention Estimation")
def evaluate_causal_uplift(req: CausalUpliftRequest):
    """
    Computes Individual Treatment Effects (ITE / CATE) via Double Machine Learning meta-learners
    to select the optimal intervention maximizing net revenue and avoiding deadweight subsidy loss.
    """
    from backend.app.causal_uplift import causal_uplift_optimizer
    res = causal_uplift_optimizer.select_optimal_intervention(
        amount_inr=req.amount_inr,
        failure_class=req.failure_class,
        attempt_count=req.attempt_count,
        bank_issuer=req.bank_issuer or "HDFC",
        customer_intent_score=req.customer_intent_score or 0.70
    )
    return {
        "success": True,
        "data": res,
        "timestamp": time.time()
    }


@router.post("/api/v1/recovery/conformal-predict", summary="Conformal Risk-Bounded Recovery Prediction Interval")
def predict_conformal_bounds(req: ConformalPredictRequest):
    """
    Generates distribution-free, finite-sample calibrated prediction intervals for recovery delays.
    """
    from backend.app.conformal_predictor import conformal_predictor
    res = conformal_predictor.predict_recovery_interval(
        predicted_median_seconds=req.predicted_median_seconds,
        bank_issuer=req.bank_issuer or "HDFC",
        failure_class=req.failure_class or "TRANSIENT_GATEWAY",
        confidence_level=req.confidence_level or 0.90
    )
    return {
        "success": True,
        "data": res,
        "timestamp": time.time()
    }


class GNNCascadeRequest(BaseModel):
    initial_failed_bank: str = Field(default="SBI", description="Shock originator bank (e.g. SBI, HDFC)")
    failure_severity: Optional[float] = Field(default=0.85, description="Shock magnitude (0.0 to 1.0)")

class PINNQueueRequest(BaseModel):
    bank_issuer: str = Field(default="HDFC", description="Bank switch name")
    current_queue_depth: Optional[int] = Field(default=1500, description="Pending transaction queue depth")
    inbound_rate_lambda: Optional[float] = Field(default=450.0, description="Inbound surge arrival rate (TPS)")
    service_rate_mu: Optional[float] = Field(default=600.0, description="Bank nominal capacity (TPS)")
    switch_degradation_factor: Optional[float] = Field(default=0.40, description="Outage degradation factor")

class CBDCMintRequest(BaseModel):
    payment_id: str = Field(default="pay_cbdc_offline_101", description="Target payment ID")
    amount_inr: float = Field(default=3500.0, description="Payment amount in INR")
    merchant_vpa: Optional[str] = Field(default="merchant.enterprise@razorpay")
    customer_wallet_id: Optional[str] = Field(default="cbdc_wallet_in_98765")


@router.post("/api/v1/research/gnn-cascade", summary="Graph Neural Network Inter-Bank Contagion Simulation")
def evaluate_gnn_cascade(req: GNNCascadeRequest):
    """
    Runs 2-layer Graph Convolutional Network forward pass over Indian Clearing Network
    to predict systemic failure cascade risks.
    """
    from backend.app.research import gnn_cascade_model
    res = gnn_cascade_model.predict_cascade_risk(
        initial_failed_bank=req.initial_failed_bank,
        failure_severity=req.failure_severity or 0.85
    )
    return {"success": True, "data": res, "timestamp": time.time()}


@router.post("/api/v1/research/federated-round", summary="Privacy-Preserving Federated Learning Round")
def trigger_federated_round():
    """
    Executes a multi-merchant FedAvg training round with (epsilon, delta)-Differential Privacy.
    """
    from backend.app.research import federated_aggregator
    res = federated_aggregator.execute_federated_round()
    return {"success": True, "data": res, "timestamp": time.time()}


@router.post("/api/v1/research/pinn-queue", summary="Physics-Informed Fluid Queue Differential Equation Solver")
def solve_pinn_queue_moment(req: PINNQueueRequest):
    """
    Integrates continuous fluid dynamic queue ODEs to determine the exact optimal retry moment.
    """
    from backend.app.research import pinn_queue_solver
    res = pinn_queue_solver.solve_optimal_dispatch_moment(
        bank_issuer=req.bank_issuer,
        current_queue_depth=req.current_queue_depth or 1500,
        inbound_rate_lambda=req.inbound_rate_lambda or 450.0,
        service_rate_mu=req.service_rate_mu or 600.0,
        switch_degradation_factor=req.switch_degradation_factor or 0.40
    )
    return {"success": True, "data": res, "timestamp": time.time()}


@router.post("/api/v1/research/cbdc-mint", summary="Mint Programmable Offline e-Rupee Recovery Escrow Token")
def mint_cbdc_token(req: CBDCMintRequest):
    """
    Mints a cryptographic e-Rupee programmable smart recovery voucher for zero-connectivity situations.
    """
    from backend.app.research import cbdc_escrow_engine
    res = cbdc_escrow_engine.mint_offline_recovery_token(
        payment_id=req.payment_id,
        amount_inr=req.amount_inr,
        merchant_vpa=req.merchant_vpa or "merchant.enterprise@razorpay",
        customer_wallet_id=req.customer_wallet_id or "cbdc_wallet_in_98765"
    )
    return {"success": True, "data": res, "timestamp": time.time()}


@router.get("/api/v1/streaming/surge-stream", summary="High-Throughput Inter-Bank Surge Simulator")
def run_surge_stream(rate_tps: int = Query(1000, ge=1, le=10000), duration_sec: float = Query(1.0, gt=0, le=10.0)):
    """
    Simulates high-throughput inter-bank clearing traffic (up to 10,000 TPS) with backpressure management.
    """
    from backend.app.streaming import interbank_simulator
    res = interbank_simulator.generate_surge_stream(rate_tps=rate_tps, duration_seconds=duration_sec)
    return {"success": True, "data": res, "timestamp": time.time()}


@router.get("/api/v1/streaming/columnar-olap", summary="ClickHouse-Style Sub-10ms OLAP Columnar Aggregation")
def query_columnar_olap(bank: Optional[str] = None, min_amount: Optional[float] = None, sample: bool = False):
    """Aggregates the invoices this deployment holds.

    Pass sample=true for the synthetic 2,500-row columnar demo; that response says
    it is synthetic. The default answer is the real invoice table, which can be
    empty.
    """
    from backend.app.streaming import columnar_analytics_store
    if sample:
        res = columnar_analytics_store.execute_olap_aggregation(bank_filter=bank, min_amount=min_amount)
    else:
        from backend.app.b2b.invoice_store import invoice_store
        res = columnar_analytics_store.aggregate_invoices(invoice_store.list_invoices(), min_amount=min_amount)
        if bank:
            res["ignored_filters"] = ["bank: invoice records carry no bank column"]
    return {"success": True, "data": res, "timestamp": time.time()}


