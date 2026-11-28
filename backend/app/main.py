import os
import uuid
import time
import logging
import re
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional, List

from fastapi import FastAPI, HTTPException, Request, status, Response
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
try:
    import structlog
except ImportError:
    structlog = None

from backend.app.config import settings
from backend.app.middleware.rate_limiter import SlidingWindowRateLimiter
from backend.app.middleware.resilience import RequestResilienceMiddleware

# Shared Telemetry Services and Metrics Singletons
from backend.app.services.telemetry_service import (
    s_logger,
    logger,
    LIVE_LOGS_BUFFER,
    LATEST_BENCHMARK_CACHE,
    ACTIVE_SECURITY_ALERTS,
    log_system_event,
    RECOVERY_REQUESTS_TOTAL,
    RECOVERED_GMV_INR,
    DIAGNOSTIC_LATENCY_HISTOGRAM,
    IDEMPOTENCY_COLLISIONS_TOTAL
)

# Core Recovery Pipeline Service (Re-exported for backward compatibility)
from backend.app.services.recovery_execution_service import execute_recovery_pipeline

# Modular Route Controllers
from backend.app.routes.system import router as system_router
from backend.app.routes.benchmarks import router as benchmarks_router
from backend.app.routes.recovery import (
    router as recovery_router,
    SimulatedFailureRequest,
    UpiQrRequest,
    InspectTokenRequest,
    BulkJsonRequest
)
from backend.app.routes.b2b import router as b2b_router
from backend.app.routes.communication import router as communication_router
from backend.app.routes.audit import router as audit_router
from backend.app.routes.telemetry import router as telemetry_router
from backend.app.routes.copilot import router as copilot_router
from backend.app.routes.aws_router import router as aws_router
from backend.app.routes.cfo import router as cfo_router
from backend.app.routes.memory import router as memory_router
from backend.app.routes.gateways import router as gateways_router
from backend.app.routes.evaluation import router as evaluation_router
from backend.app.routes.live_stream import router as live_stream_router
from backend.app.routes.cloudflare import router as cloudflare_router
from backend.app.routes.agency import router as agency_router

TAGS_METADATA = [
    {
        "name": "System & Telemetry",
        "description": "Health checks, system diagnostics, and Prometheus SRE metrics.",
    },
    {
        "name": "Fast-Loop Recovery Engine",
        "description": "Autonomous real-time diagnostic engine, Weibull hazard curves, and dynamic UPI/mandate retries.",
    },
    {
        "name": "Deep-Loop B2B Voice & PTP",
        "description": "Deterministic Finite State Machine (FSM) voice agent for invoice mutation and Promise-to-Pay (PTP) scheduling.",
    },
    {
        "name": "Cryptographic Audit Ledger",
        "description": "Sequential SHA-256 Merkle hash chain verification and forensic ledger export.",
    },
    {
        "name": "Production Benchmarks",
        "description": "100-case held-out production benchmark evaluation and GMV recovery telemetry.",
    },
    {
        "name": "Executive CFO Governance",
        "description": "Zero-trust executive approval queue with cryptographic audit chaining and dual-key signoff.",
    },
    {
        "name": "AWS Zero-Trust Security",
        "description": "Formal AWS Cedar policy enforcement engine and zero-trust evaluation.",
    },
    {
        "name": "AWS Generative AI",
        "description": "Amazon Bedrock foundation model orchestration for voice synthesis and dispute parsing.",
    },
    {
        "name": "AI Evaluation & Observability",
        "description": "Ragas, DeepEval, and LangGraph/CrewAI agentic metrics and evaluation testbench.",
    }
]

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup config validation, managed background daemons, and graceful resource shutdown."""
    readiness_issues = settings.validate_production_readiness()
    for issue in readiness_issues:
        logger.warning(f"[STARTUP_CONFIG_CHECK] {issue}")

    if not os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("OMNIREVIVE_DISABLE_DAEMONS", "0") != "1":
        try:
            from backend.app.agency_swarm import start_continuous_agency_swarm
            from backend.app.services.email_report_service import start_daily_10am_scheduler
            start_continuous_agency_swarm()
            start_daily_10am_scheduler()
        except Exception as exc:
            logger.warning(f"[LIFESPAN] Daemon startup skipped: {exc}")

    yield

    try:
        from backend.app.agency_swarm import stop_continuous_agency_swarm
        from backend.app.services.email_report_service import stop_daily_10am_scheduler
        from backend.app.security import close_all_db_connections, idempotency_store
        stop_continuous_agency_swarm()
        stop_daily_10am_scheduler()
        if getattr(idempotency_store, "redis_client", None):
            try:
                idempotency_store.redis_client.close()
            except Exception:
                pass
        closed = close_all_db_connections()
        logger.info(f"[LIFESPAN] Graceful shutdown complete (closed {closed} SQLite connections).")
    except Exception as exc:
        logger.warning(f"[LIFESPAN] Shutdown cleanup warning: {exc}")


app = FastAPI(
    title="OmniRevive-OS API",
    lifespan=lifespan,
    description="""
# 🚀 OmniRevive-OS Universal Control Plane API

Universal Autonomous AI Revenue Recovery Control Plane with Zero-Trust Guardrails, Weibull Hazard Retrier, Qdrant Vector Memory & Trilingual Voice PTP Engine.

### 🏛️ Universal Architecture Highlights:
* **Multi-Rail Adaptability:** Compatible with Indian payment rails & gateways (Juspay HyperSDK, Cashfree, PhonePe Switch, CRED, Razorpay, Stripe).
* **Tier 1 (Fast-Loop):** Sub-millisecond error classification, Weibull hazard survival modeling, and dynamic UPI QR recovery.
* **Tier 2 (Deep-Loop):** Trilingual conversational voice FSM (Telugu, Hindi, English) for B2B disputes & PTP calendar locks.
* **Tier 3 (Policy Gatekeeper):** Zero-trust compliance rules enforcing TRAI quiet hours (21:00-09:00 IST), maximum discount caps (<=10%, <=INR 500), and distributed CAS idempotency (0 double-debits).
* **Semantic Memory:** On-device Qdrant vector memory collection for failure precedents.
* **Audit Ledger:** SHA-256 sequential hash chaining ensuring 100% cryptographic continuity.
    """,
    version=settings.APP_VERSION,
    openapi_tags=TAGS_METADATA,
    contact={
        "name": "OmniRevive Core Engineering Team",
        "url": "https://github.com/Samrudh2006/Razorpay-Target-0.1percent-"
    },
    license_info={
        "name": "MIT",
        "url": "https://opensource.org/licenses/MIT"
    }
)

# Enterprise Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    trace_id = request.headers.get("X-Trace-ID", "")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", trace_id):
        # Reject oversized or odd client values so they cannot forge log lines.
        trace_id = f"tr_{uuid.uuid4().hex[:12]}"
    request.state.trace_id = trace_id
    
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if "/communication/" in request.url.path and request.url.path.endswith("/html"):
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    else:
        response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(self), payment=(self)"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    
    csp_directives = [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://challenges.cloudflare.com https://static.cloudflareinsights.com",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: blob: https:",
        "connect-src 'self' ws: wss: https:",
        "frame-src 'self' https://challenges.cloudflare.com",
        "media-src 'self' blob: data:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'"
    ]
    response.headers["Content-Security-Policy"] = "; ".join(csp_directives)
    response.headers["X-Trace-ID"] = trace_id
    _p = request.url.path
    if not (_p == "/" or _p.startswith(("/assets", "/static", "/pages", "/docs", "/copilot_avatar", "/aws_logo", "/robots.txt", "/sitemap.xml", "/llms", "/.well-known"))):
        response.headers["Cross-Origin-Resource-Policy"] = "same-site"
    if request.url.path.startswith("/assets") or request.url.path.startswith("/static"):
        if "v=" in str(request.query_params):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response

# Standardized Error Handling Middleware & Exception Handlers
from starlette.exceptions import HTTPException as StarletteHTTPException

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    log_system_event("WARN", "HTTP", f"HTTP {exc.status_code}: {exc.detail}", trace_id=trace_id)
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", "") and not request.url.path.startswith(("/api", "/v1", "/communication")):
        _nf = os.path.join(frontend_dir, "404.html")
        if os.path.exists(_nf):
            return FileResponse(_nf, status_code=404, media_type="text/html; charset=utf-8", headers={"X-Trace-ID": trace_id})
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "code": f"HTTP_{exc.status_code}",
                "message": exc.detail
            },
            "trace_id": trace_id,
            "timestamp": time.time()
        }
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    log_system_event("WARN", "SchemaValidation", "Payload failed schema validation", trace_id=trace_id)
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {
                "code": "SCHEMA_VALIDATION_ERROR",
                "message": "Input payload failed schema validation.",
                "details": exc.errors()
            },
            "trace_id": trace_id,
            "timestamp": time.time()
        }
    )

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
    logger.error(f"[UNHANDLED_EXCEPTION] Trace {trace_id}: {exc}", exc_info=True)
    log_system_event("ERROR", "UnhandledException", str(exc), trace_id=trace_id)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An internal error occurred. Execution safely contained."
            },
            "trace_id": trace_id,
            "timestamp": time.time()
        }
    )

# Security and Rate Limiting Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SlidingWindowRateLimiter)
# Outermost: times every request (including 429s from the limiter) and records error-rate metrics
app.add_middleware(RequestResilienceMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500)

# Static Asset Serving & Dashboard Root
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
docs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs"))

if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")
    assets_dir = os.path.join(frontend_dir, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

if os.path.exists(docs_dir):
    app.mount("/docs-assets", StaticFiles(directory=docs_dir), name="docs_assets")

@app.get("/copilot_avatar.jpg")
async def serve_copilot_avatar():
    img_path = os.path.join(frontend_dir, "assets", "copilot_avatar.jpg")
    if not os.path.exists(img_path):
        img_path = os.path.join(frontend_dir, "copilot_avatar.jpg")
    if os.path.exists(img_path):
        return FileResponse(img_path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})
    raise HTTPException(status_code=404, detail="Avatar image not found")

@app.get("/aws_logo.png")
async def serve_aws_logo():
    img_path = os.path.join(frontend_dir, "assets", "aws_logo.png")
    if not os.path.exists(img_path):
        img_path = os.path.join(frontend_dir, "aws_logo.png")
    if os.path.exists(img_path):
        return FileResponse(img_path, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable"})
    raise HTTPException(status_code=404, detail="AWS logo image not found")

@app.get("/robots.txt")
async def serve_robots():
    robots_path = os.path.join(frontend_dir, "robots.txt")
    if os.path.exists(robots_path):
        return FileResponse(robots_path, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
    return Response(content="User-agent: *\nAllow: /\nSitemap: https://omnirevive-os.antideploy.com/sitemap.xml\n", media_type="text/plain")

@app.get("/sitemap.xml")
async def serve_sitemap():
    sitemap_path = os.path.join(frontend_dir, "sitemap.xml")
    if os.path.exists(sitemap_path):
        return FileResponse(sitemap_path, media_type="application/xml; charset=utf-8", headers={"Cache-Control": "public, max-age=3600"})
    raise HTTPException(status_code=404, detail="Sitemap not found")

@app.get("/llms.txt")
@app.get("/.well-known/llms.txt")
async def serve_llms_txt():
    llms_path = os.path.join(frontend_dir, "llms.txt")
    if os.path.exists(llms_path):
        return FileResponse(llms_path, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="llms.txt not found")

@app.get("/llms-full.txt")
async def serve_llms_full_txt():
    llms_full_path = os.path.join(frontend_dir, "llms-full.txt")
    if os.path.exists(llms_full_path):
        return FileResponse(llms_full_path, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
    raise HTTPException(status_code=404, detail="llms-full.txt not found")

SEO_PAGE_ROUTES = {
    "/ai-revenue-recovery": "ai-revenue-recovery.html",
    "/payment-failure-recovery": "payment-failure-recovery.html",
    "/b2b-dispute-resolution": "b2b-dispute-resolution.html",
    "/architecture": "architecture.html",
    "/idempotency-protection": "idempotency-protection.html",
    "/audit-ledger": "audit-ledger.html",
    "/benchmarks": "benchmarks.html",
    "/faq": "faq.html",
    "/documentation": "documentation.html",
    "/about": "about.html",
    "/privacy": "privacy.html",
    "/terms": "terms.html"
}

def _serve_seo_page(filename: str):
    page_path = os.path.join(frontend_dir, "pages", filename)
    if os.path.exists(page_path):
        return FileResponse(page_path, media_type="text/html; charset=utf-8", headers={"Cache-Control": "public, max-age=3600"})
    raise HTTPException(status_code=404, detail=f"Page {filename} not found")

@app.get("/ai-revenue-recovery", response_class=HTMLResponse)
async def serve_ai_revenue_recovery():
    return _serve_seo_page("ai-revenue-recovery.html")

@app.get("/payment-failure-recovery", response_class=HTMLResponse)
async def serve_payment_failure_recovery():
    return _serve_seo_page("payment-failure-recovery.html")

@app.get("/b2b-dispute-resolution", response_class=HTMLResponse)
async def serve_b2b_dispute_resolution():
    return _serve_seo_page("b2b-dispute-resolution.html")

@app.get("/architecture", response_class=HTMLResponse)
async def serve_architecture():
    return _serve_seo_page("architecture.html")

@app.get("/idempotency-protection", response_class=HTMLResponse)
async def serve_idempotency_protection():
    return _serve_seo_page("idempotency-protection.html")

@app.get("/audit-ledger", response_class=HTMLResponse)
async def serve_audit_ledger():
    return _serve_seo_page("audit-ledger.html")

@app.get("/benchmarks", response_class=HTMLResponse)
async def serve_benchmarks():
    return _serve_seo_page("benchmarks.html")

@app.get("/faq", response_class=HTMLResponse)
async def serve_faq():
    return _serve_seo_page("faq.html")

@app.get("/documentation", response_class=HTMLResponse)
async def serve_documentation():
    return _serve_seo_page("documentation.html")

@app.get("/about", response_class=HTMLResponse)
async def serve_about():
    return _serve_seo_page("about.html")

@app.get("/privacy", response_class=HTMLResponse)
async def serve_privacy():
    return _serve_seo_page("privacy.html")

@app.get("/terms", response_class=HTMLResponse)
async def serve_terms():
    return _serve_seo_page("terms.html")


@app.get("/favicon.ico", include_in_schema=False)
async def serve_favicon():
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        "<rect width='32' height='32' rx='8' fill='%230c2340'/>"
        "<path d='M18 3L5 18h11l-2 11 13-15H16l2-14z' fill='%2338bdf8'/>"
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    """Serves the OmniRevive-OS Universal Control Plane Dashboard."""
    frontend_path = os.path.join(frontend_dir, "index.html")
    if os.path.exists(frontend_path):
        with open(frontend_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>OmniRevive-OS Universal Control Plane Running</h1>"

# Register Modular Routers
app.include_router(system_router)
app.include_router(benchmarks_router)
app.include_router(recovery_router)
app.include_router(b2b_router)
app.include_router(communication_router)
app.include_router(audit_router)
app.include_router(telemetry_router)
app.include_router(copilot_router)
app.include_router(aws_router)
app.include_router(cfo_router)
app.include_router(memory_router)
app.include_router(gateways_router)
app.include_router(evaluation_router)
app.include_router(live_stream_router)
app.include_router(cloudflare_router)
app.include_router(agency_router)
