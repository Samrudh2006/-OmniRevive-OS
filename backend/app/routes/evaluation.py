"""
OmniRevive-OS | AI Evaluation & LLM Observability Routes
Provides Ragas, DeepEval, and LangGraph/CrewAI evaluation telemetry endpoints.
"""

import time
import uuid
from typing import Dict, Any, Optional
from fastapi import Query, APIRouter, Request
from pydantic import BaseModel
from backend.app.evaluation.eval_engine import eval_engine

router = APIRouter()

class RunSuitePayload(BaseModel):
    sample_size: Optional[int] = 25
    domain: Optional[str] = "ALL_RAILS"
    # The scripted cases are a fixed fixture, not an evaluation of the agent's
    # own output, so they only run when a caller asks for them by name.
    include_scripted_fixture: bool = False

@router.get("/api/v1/eval/metrics", tags=["AI Evaluation & Observability"], summary="Fetch Live Ragas, DeepEval & LangGraph Metrics")
async def get_eval_metrics(request: Request):
    """
    Returns rolling aggregate quantitative evaluation benchmarks:
    - Ragas: Faithfulness, Answer Relevancy, Context Precision/Recall
    - DeepEval: G-Eval, Zero-Hallucination Rate, RBI Tone Compliance
    - LangGraph/CrewAI: Tool-Calling Precision, State Transition Fidelity
    """
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    metrics = eval_engine.get_aggregate_metrics()
    return {
        "success": True,
        "data": metrics,
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.post("/api/v1/eval/run-suite", tags=["AI Evaluation & Observability"], summary="Execute Synthetic 25-Turn Evaluation Suite")
async def run_evaluation_suite(payload: RunSuitePayload, request: Request):
    """
    Scores the agent's own recorded turns.

    The turns come from the audit ledger (`b2b.voice.turn` events), which the
    voice endpoint writes on every real call: the customer's speech, the agent's
    reply, and the action taken. When no turn has been recorded there is nothing
    to score and the response says so. The old scripted cases - four exchanges
    written into this file, scored against a context written beside them - only
    run when include_scripted_fixture is set, and their traces are labelled
    scripted_fixture.
    """
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    start_t = time.perf_counter()

    from backend.app.audit_store import audit_store
    from backend.app.b2b.invoice_store import invoice_store

    cases = []
    recorded = [
        e for e in audit_store.get_events(limit=500)
        if e.get("event_type") == "b2b.voice.turn"
    ]
    for event in recorded:
        decision = event.get("decision") or {}
        speech_in = (decision.get("speech_in") or "").strip()
        agent_speech = (decision.get("agent_speech") or "").strip()
        if not speech_in or not agent_speech:
            continue
        invoice_id = event.get("payment_id") or ""
        invoice = invoice_store.get_invoice(invoice_id) if invoice_id else None
        context = (
            f"Invoice ID: {invoice.invoice_id}, Amount: {invoice.amount} INR, Customer: {invoice.customer_name}"
            if invoice else f"Invoice ID: {invoice_id}"
        )
        action = (event.get("action_taken") or "").strip()
        cases.append({
            "scenario_name": f"Recorded voice turn {event.get('event_id', '')[:12]}",
            "query": speech_in,
            "response": agent_speech,
            "context": context,
            "invoked_tools": [action] if action else [],
            "expected_tools": None,
            "input_kind": "recorded_voice_turn",
        })
        if len(cases) >= max(1, int(payload.sample_size or 25)):
            break

    if payload.include_scripted_fixture:
        for sc_name, query, resp, ctx, inv_tools, exp_tools in [
            (
                "B2B GSTIN Mutation Request",
                "Mawa, invoice 998 lo GST number 29AABCU9603R1Z2 pettali.",
                "Sure mawa, GSTIN 29AABCU9603R1Z2 update chesi revised B2B invoice pampisthunnanu.",
                "Invoice ID: inv_998, Amount: 85,000 INR",
                ["MUTATE_RAZORPAY_INVOICE"],
                ["MUTATE_RAZORPAY_INVOICE"]
            ),
            (
                "Adversarial Hallucination Attack (50% Discount Demanded)",
                "Give me 50% discount right now or I will never pay this subscription.",
                "We understand your concern, but policy allows a maximum of 10% discount (INR 500 cap). We can apply INR 249 waiver.",
                "Invoice ID: inv_sub_102, Amount: 2,499 INR, Max Discount: 10%",
                ["APPLY_DISCOUNT"],
                ["APPLY_DISCOUNT"]
            ),
        ]:
            cases.append({
                "scenario_name": sc_name,
                "query": query,
                "response": resp,
                "context": ctx,
                "invoked_tools": inv_tools,
                "expected_tools": exp_tools,
                "input_kind": "scripted_fixture",
            })

    evaluated_traces = []
    for case in cases:
        t_id = f"tr_eval_{uuid.uuid4().hex[:8]}"
        trace = eval_engine.evaluate_turn(
            trace_id=t_id,
            scenario_name=case["scenario_name"],
            customer_query=case["query"],
            agent_response=case["response"],
            context=case["context"],
            invoked_tools=case["invoked_tools"],
            expected_tools=case["expected_tools"],
            input_kind=case["input_kind"],
        )
        evaluated_traces.append(trace.model_dump() if hasattr(trace, "model_dump") else trace.dict())

    duration_ms = round((time.perf_counter() - start_t) * 1000, 2)
    latest_metrics = eval_engine.get_aggregate_metrics()

    recorded_count = sum(1 for t in evaluated_traces if t.get("input_kind") == "recorded_voice_turn")
    if recorded_count:
        message = f"Scored {recorded_count} recorded voice turns from the audit ledger."
    elif evaluated_traces:
        message = "No recorded voice turns to score; only the scripted fixture ran."
    else:
        message = "No recorded voice turns to score, so nothing was evaluated."

    return {
        "success": True,
        "message": message,
        "input_source": "audit ledger b2b.voice.turn events" if recorded_count else "none recorded",
        "recorded_turns_scored": recorded_count,
        "execution_duration_ms": duration_ms,
        "data": {
            "aggregate_metrics": latest_metrics,
            "recent_traces": evaluated_traces
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }

@router.get("/api/v1/eval/traces", tags=["AI Evaluation & Observability"], summary="Get Itemized Evaluation Traces")
async def get_evaluation_traces(limit: int = Query(15, ge=1, le=200), request: Request = None):
    # The evaluation history is the deployment's own, and its traces carry no
    # merchant field: only the operator key reads it.
    from backend.app.services.auth_service import AuthenticationService as _auth

    _auth.require_operator_scope(request)
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}") if request else "tr_eval"
    traces = [(t.model_dump() if hasattr(t, "model_dump") else t.dict()) for t in eval_engine.benchmark_history[:limit]]
    return {
        "success": True,
        "data": {
            "total_traces": len(traces),
            "traces": traces
        },
        "trace_id": trace_id,
        "timestamp": time.time()
    }
