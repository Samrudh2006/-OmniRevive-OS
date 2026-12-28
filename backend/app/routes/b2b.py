import asyncio
import time
import uuid
import hashlib
import logging
import sys
from collections import OrderedDict
from typing import Optional, Any, Dict
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, Request, HTTPException, status, Response

logger = logging.getLogger("OmniRevive.B2B.VoiceRoute")

# Caches only audio rendered from the exact input text by this local engine.
_VOICE_CACHE = OrderedDict()
_VOICE_WORKERS = asyncio.Semaphore(2)

from backend.app.b2b.voice_agent import (
    b2b_voice_engine,
    VoiceDialogueTurnRequest,
    VoiceDialogueResponse,
    detect_recommended_voice,
    VOICE_AI_MODELS_REGISTRY
)
from backend.app.b2b.invoice_store import invoice_store
from backend.app.b2b.ptp_engine import ptp_store
from backend.app.b2b.state_machine import b2b_fsm
from backend.app.audit_store import audit_store
from backend.app.services.demo_session import require_demo_session
from backend.app.services.auth_service import auth_service
from backend.app.services.telemetry_service import log_system_event

router = APIRouter()

class InvoiceMutationRequest(BaseModel):
    field: str = Field(..., max_length=64)
    new_value: Any
    reason: Optional[str] = Field(default="Manual dashboard instruction", max_length=500)

@router.post("/api/v1/b2b/voice/turn", tags=["Deep-Loop B2B Voice & PTP"], summary="Process Autonomous B2B Voice Turn")
async def handle_b2b_voice_turn(req: VoiceDialogueTurnRequest, request: Request):
    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    response = b2b_voice_engine.process_customer_turn(req)
    now_ist_str = time.strftime("%I:%M:%S %p", time.gmtime(time.time() + 5.5 * 3600))
    
    # Audit Voice Turn
    audit_commit = audit_store.record_event(
        trace_id=trace_id,
        merchant_id="merchant_123",
        payment_id=req.invoice_id,
        event_type="b2b.voice.turn",
        failure_class="B2B_OVERDUE_INVOICE",
        decision={
            "speech_in": req.customer_speech_text,
            "intent": response.intent_detected,
            "agent_speech": response.agent_speech_response
        },
        policy_verdict="ALLOWED",
        action_taken=response.action_taken,
        gateway_result=response.new_invoice_details
    )

    log_system_event("INFO", "B2BVoice", f"Processed voice turn for {req.invoice_id}: {response.action_taken}", trace_id=trace_id)

    data_payload = response.model_dump()
    data_payload["timestamp_ist"] = now_ist_str
    data_payload["audit_event_id"] = audit_commit["event_id"]
    data_payload["audit_hash"] = audit_commit["current_hash"]

    return {
        "success": True,
        "data": data_payload,
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/ptp/active", tags=["Deep-Loop B2B Voice & PTP"], summary="Fetch Active Promise-to-Pay Records")
async def get_active_ptp_records(request: Request):
    # A promise-to-pay carries a customer contact and an amount and has no
    # merchant field, so it cannot be scoped to one merchant: it is the
    # deployment's, and only the operator key reads it.
    auth_service.require_operator_scope(request)
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    records = ptp_store.get_all_ptp_records()
    active = [r for r in records if (getattr(r, "status", None) or (r.get("status") if isinstance(r, dict) else None)) == "PTP_ACTIVE"]
    return {
        "success": True,
        "data": {
            "total_active_locks": len(active),
            "ptp_records": [(r.model_dump() if hasattr(r, "model_dump") else r) for r in active]
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/invoices/{invoice_id}", tags=["Enterprise Invoices"], summary="Get Live Invoice State")
async def get_invoice_details(invoice_id: str, request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    from backend.app.b2b.invoice_store import DEMO_INVOICE_IDS
    if invoice_id in DEMO_INVOICE_IDS:
        # Sandbox id: materialised on demand so the sandbox page can show it working.
        invoice_store.ensure_demo_invoice(invoice_id)
    else:
        # A real invoice id is never readable without a credential, not even in
        # demo mode, so an anonymous caller cannot tell which ids exist.
        auth_service.verify_request_auth(request, required_role="Role::Finance_Officer", allow_demo=False)
    inv = invoice_store.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice {invoice_id} not found")
    return {
        "success": True,
        "data": inv.model_dump(),
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.post("/api/v1/invoices/{invoice_id}/mutate", dependencies=[Depends(require_demo_session)], tags=["Enterprise Invoices"], summary="Mutate Invoice Field On-Demand")
async def mutate_invoice_endpoint(invoice_id: str, req: InvoiceMutationRequest, request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    _, actor, _ = auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    # The store auto-creates placeholder invoices for internal flows; the public API
    # must not mint invoices. A sandbox id is the exception and is materialised on
    # demand, exactly as the invoice GET does, so the sandbox page can mutate the
    # invoice it just displayed without a prior read in the same process.
    from backend.app.b2b.invoice_store import DEMO_INVOICE_IDS
    if invoice_id in DEMO_INVOICE_IDS and not invoice_store.get_invoice(invoice_id):
        invoice_store.ensure_demo_invoice(invoice_id)
    if not invoice_store.get_invoice(invoice_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice {invoice_id} not found")
    try:
        inv = invoice_store.mutate_invoice_field(
            invoice_id=invoice_id,
            field=req.field,
            new_value=req.new_value,
            reason=req.reason or "API Mutation",
            operator=actor
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice {invoice_id} not found")
    audit_store.record_event(
        trace_id=trace_id,
        merchant_id="merchant_123",
        payment_id=invoice_id,
        event_type="invoice.field.mutated",
        failure_class="MUTATION",
        decision={"field": req.field, "new_value": req.new_value},
        policy_verdict="ALLOWED",
        action_taken=f"MUTATE_{req.field.upper()}",
        gateway_result={"invoice": inv.model_dump()}
    )
    return {
        "success": True,
        "data": inv.model_dump(),
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/b2b/session/{invoice_id}/state", tags=["Deep-Loop B2B Voice & PTP"], summary="Fetch Durable B2B FSM State for Invoice")
async def get_b2b_invoice_state(invoice_id: str, request: Request):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    from backend.app.b2b.invoice_store import DEMO_INVOICE_IDS
    if invoice_id not in DEMO_INVOICE_IDS:
        auth_service.verify_request_auth(request, required_role="Role::Finance_Officer", allow_demo=False)
    state = b2b_fsm.get_state(invoice_id)
    history = b2b_fsm.get_history(invoice_id)
    return {
        "success": True,
        "data": {
            "invoice_id": invoice_id,
            "current_state": state,
            "total_transitions": len(history),
            "latest_transition": history[-1].model_dump() if history else None
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/b2b/session/{invoice_id}/history", tags=["Deep-Loop B2B Voice & PTP"], summary="Fetch Durable B2B FSM Transition History")
async def get_b2b_invoice_history(invoice_id: str, request: Request):
    from backend.app.b2b.invoice_store import DEMO_INVOICE_IDS
    if invoice_id not in DEMO_INVOICE_IDS:
        auth_service.verify_request_auth(request, required_role="Role::Finance_Officer", allow_demo=False)
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    history = b2b_fsm.get_history(invoice_id)
    return {
        "success": True,
        "data": {
            "invoice_id": invoice_id,
            "history": [h.model_dump() for h in history]
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/b2b/voice/models", tags=["Deep-Loop B2B Voice & PTP"], summary="Fetch Voice AI STT & TTS Models Registry")
async def get_voice_ai_models():
    """
    Returns the next-generation open acoustic models registry for ASR and TTS
    including ai4bharat, Kokoro-82M, Whisper Turbo, OmniVoice, Qwen3-TTS, and XTTS-v2.
    """
    return {
        "success": True,
        "data": VOICE_AI_MODELS_REGISTRY,
        "timestamp": time.time()
    }

class VoiceSynthesisPayload(BaseModel):
    text: str
    voice: Optional[str] = "en-IN-NeerjaExpressiveNeural"

async def _synthesize_neural_voice_impl(
    request: Request,
    text: Optional[str] = None,
    voice: Optional[str] = "en-IN-NeerjaExpressiveNeural"
):
    """Shared implementation for GET and POST neural speech synthesis."""
    input_text = text
    if request.method == "POST":
        try:
            payload = VoiceSynthesisPayload.model_validate(await request.json())
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="Provide text and an optional voice name.")
        input_text, voice = payload.text, payload.voice
    clean_text = (input_text or "").strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Text parameter cannot be empty.")
    if len(clean_text) > 5000:
        raise HTTPException(status_code=413, detail="Text too long: maximum 5000 characters per synthesis request.")
    if "\x00" in clean_text:
        raise HTTPException(status_code=400, detail="Text contains an unsupported control character.")
    requested = (voice or "auto").lower()
    if requested.startswith(("te-", "te_")) or any("\u0c00" <= c <= "\u0c7f" for c in clean_text):
        language = "te"
    elif requested.startswith(("hi-", "hi_")) or any("\u0900" <= c <= "\u097f" for c in clean_text):
        language = "hi"
    else:
        recommendation = detect_recommended_voice(clean_text).lower()
        language = recommendation.split("-")[0] if requested == "auto" else "en"
    key = hashlib.sha256(f"{language}:{clean_text}".encode("utf-8")).digest()
    started = time.perf_counter()
    async with _VOICE_WORKERS:
        audio = _VOICE_CACHE.get(key)
        cached = audio is not None
        if cached:
            _VOICE_CACHE.move_to_end(key)
        else:
            worker = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "backend.app.b2b.local_speech", language,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            try:
                audio, _ = await asyncio.wait_for(worker.communicate(clean_text.encode("utf-8")), timeout=8)
            except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
                if worker.returncode is None:
                    worker.kill()
                await worker.wait()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise HTTPException(status_code=503, detail="Local speech synthesis timed out.") from exc
            if worker.returncode or not audio.startswith(b"RIFF"):
                raise HTTPException(status_code=503, detail="Local speech synthesis is unavailable.")
            if len(audio) <= 2 * 1024 * 1024:
                _VOICE_CACHE[key] = audio
                while len(_VOICE_CACHE) > 16:
                    _VOICE_CACHE.popitem(last=False)
    return Response(content=audio, media_type="audio/wav", headers={
        "X-Cache": "HIT" if cached else "MISS",
        "X-Voice-Engine": "eSpeak NG",
        "X-Voice-Language": language,
        "X-Acoustic-Sample-Rate": "22050",
        "X-Synthesis-Latency-Ms": f"{(time.perf_counter() - started) * 1000:.2f}",
        "Cache-Control": "no-store",
    })

@router.get("/api/v1/b2b/voice/synthesize", tags=["Deep-Loop B2B Voice & PTP"], summary="Synthesize Local Speech Audio (GET)", operation_id="synthesize_neural_voice_get")
async def synthesize_neural_voice_get(
    request: Request,
    text: Optional[str] = None,
    voice: Optional[str] = "en-IN-NeerjaExpressiveNeural"
):
    return await _synthesize_neural_voice_impl(request=request, text=text, voice=voice)


@router.get("/api/v1/b2b/llm/chain", tags=["Deep-Loop B2B Voice & PTP"], summary="Open-Weight Model Fallback Chain Status")
async def get_llm_chain_status():
    """Which open-weight providers are configured, and who answered last.

    Reports presence of a key, never the key itself.
    """
    from backend.app.b2b.llm_chain import chain_status
    return {"success": True, "data": chain_status(), "timestamp": time.time()}


@router.post("/api/v1/b2b/voice/synthesize", tags=["Deep-Loop B2B Voice & PTP"], summary="Synthesize Local Speech Audio (POST)", operation_id="synthesize_neural_voice_post")
async def synthesize_neural_voice_post(
    request: Request,
    text: Optional[str] = None,
    voice: Optional[str] = "en-IN-NeerjaExpressiveNeural"
):
    return await _synthesize_neural_voice_impl(request=request, text=text, voice=voice)


# ---------------------------------------------------------------------------
# VoxCPM Real-Time Spoken Epistemics & Full-Duplex Streaming Endpoints
# ---------------------------------------------------------------------------
from backend.app.b2b.voxcpm_streaming_engine import voxcpm_engine, EpistemicStateTracker

class VoxCPMStreamRequest(BaseModel):
    text_prompt: str = Field(..., max_length=2000)
    lang_code: Optional[str] = Field(default="te-IN", max_length=16)
    epistemic_mode: Optional[str] = Field(default="AUTO", max_length=32)

class EpistemicUpdateRequest(BaseModel):
    user_utterance: str = Field(..., max_length=2000)
    acoustic_pause_ms: Optional[float] = 0.0

@router.post("/api/v1/b2b/voice/voxcpm-stream", tags=["VoxCPM Spoken Epistemics"], summary="Generate VoxCPM Frame Metadata (No Audio Returned)")
async def voxcpm_stream_audio_chunks(req: VoxCPMStreamRequest, request: Request):
    """
    Returns frame metadata for a deterministic sine carrier: frame count, sample
    rate, per-frame byte length, and the measured in-process time to build the
    first frame. No PCM is returned and no speech is synthesized, so the payload
    says so rather than implying audio was delivered.
    """
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    chunks = list(voxcpm_engine.stream_speech_chunks(
        text_prompt=req.text_prompt,
        lang_code=req.lang_code or "te-IN",
        epistemic_mode=req.epistemic_mode or "AUTO"
    ))
    return {
        "success": True,
        "data": {
            "prompt": req.text_prompt,
            "lang_code": req.lang_code,
            "total_chunks_streamed": len(chunks),
            "first_frame_generation_ms": chunks[0]["first_frame_generation_ms"] if chunks else None,
            "first_frame_generation_measures": "in-process time to build the first frame; no audio is delivered to a listener",
            "audio_pcm16_included": False,
            "synthesis": "sine_carrier_tone",
            "sample_rate_hz": voxcpm_engine.sample_rate,
            "chunks_sample": chunks[:3]
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.post("/api/v1/b2b/voice/voxcpm-barge-in", tags=["VoxCPM Spoken Epistemics"], summary="Execute Interruption Cut-Off (In-Process Transition)")
async def voxcpm_barge_in(request: Request):
    """
    Records an interruption state transition and reports its measured in-process
    duration. No audio pipeline is attached to this service, so the payload
    states that instead of publishing a cut-off latency for playback."""
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    result = voxcpm_engine.handle_barge_in_interruption()
    return {
        "success": True,
        "data": result,
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.post("/api/v1/b2b/voice/voxcpm-epistemics", tags=["VoxCPM Spoken Epistemics"], summary="Update Conversational Epistemic Stance")
async def voxcpm_update_epistemic_state(req: EpistemicUpdateRequest, request: Request):
    """Updates mutual belief state, hesitation score, and selects empathetic backchannels."""
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    update = voxcpm_engine.epistemic_tracker.update_epistemic_state(
        user_utterance=req.user_utterance,
        acoustic_pause_ms=req.acoustic_pause_ms or 0.0
    )
    return {
        "success": True,
        "data": update,
        "trace_id": trace_id,
        "timestamp": time.time()
    }


class WhatsAppFlowRequest(BaseModel):
    recipient_phone: str = Field(..., min_length=5, max_length=32)
    invoice_id: str = Field(..., min_length=1, max_length=64)
    amount_inr: float = Field(..., gt=0)
    proposed_discount_pct: float = Field(default=0.0, ge=0.0, le=50.0)


@router.post("/api/v1/b2b/whatsapp-flow", dependencies=[Depends(require_demo_session)], tags=["Deep-Loop B2B Voice & PTP"], summary="Generate WhatsApp Flow 2.0 UPI Recovery Payload")
async def generate_whatsapp_flow_payload(req: WhatsAppFlowRequest, request: Request):
    """Builds a WhatsApp Flow 2.0 interactive UPI payment payload with Cedar discount clamping."""
    auth_service.verify_request_auth(request, required_role="Role::Finance_Officer")
    from backend.app.services.whatsapp_flow_service import build_whatsapp_flow_upi_payload

    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    try:
        payload = build_whatsapp_flow_upi_payload(
            recipient_phone=req.recipient_phone,
            invoice_id=req.invoice_id,
            amount_inr=req.amount_inr,
            proposed_discount_pct=req.proposed_discount_pct,
        )
        return {
            "success": True,
            "data": {
                "invoice_id": payload.invoice_id,
                "original_amount_inr": payload.original_amount_inr,
                "discount_applied_inr": payload.discount_applied_inr,
                "payable_amount_inr": payload.payable_amount_inr,
                "upi_intent_uri": payload.upi_intent_uri,
                "flow_message": payload.flow_message,
            },
            "trace_id": trace_id,
            "timestamp": time.time(),
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


