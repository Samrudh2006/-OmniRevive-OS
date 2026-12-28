import os
import sys
import uuid
import time
import logging
import re
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional, List

from fastapi import APIRouter, FastAPI, HTTPException, Request, status, Response

from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
try:
    import structlog
except ImportError:
    structlog = None

from backend.app.asset_versions import stamp_asset_versions
from backend.app.config import Settings, settings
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
from backend.app.routes.cloudflare import router as cloudflare_router

EXPERIMENTAL_ROUTE_PREFIXES: tuple[str, ...] = (
    "/api/v1/research/",
    "/api/v1/streaming/",
    "/api/v1/edge/",
)

EXPERIMENTAL_SHOWCASE_PREFIXES: tuple[str, ...] = (
    *EXPERIMENTAL_ROUTE_PREFIXES,
    "/api/v1/eval/",
    "/api/v1/telemetry/live-stream",
    "/api/v1/telemetry/forex-rates",
    "/api/v1/telemetry/bank-pings",
    "/agency/",
)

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

frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
docs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs"))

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
    "/terms": "terms.html",
}

_APP_DESCRIPTION = """
# 🚀 OmniRevive-OS Universal Control Plane API

Universal Autonomous AI Revenue Recovery Control Plane with Zero-Trust Guardrails, Weibull Hazard Retrier, Qdrant Vector Memory & Trilingual Voice PTP Engine.

### 🏛️ Universal Architecture Highlights:
* **Multi-Rail Adaptability:** Compatible with Indian payment rails & gateways (Juspay HyperSDK, Cashfree, PhonePe Switch, CRED, Razorpay, Stripe).
* **Tier 1 (Fast-Loop):** Sub-millisecond error classification, Weibull hazard survival modeling, and dynamic UPI QR recovery.
* **Tier 2 (Deep-Loop):** Trilingual conversational voice FSM (Telugu, Hindi, English) for B2B disputes & PTP calendar locks.
* **Tier 3 (Policy Gatekeeper):** Zero-trust compliance rules enforcing TRAI quiet hours (21:00-09:00 IST), maximum discount caps (<=10%, <=INR 500), and distributed CAS idempotency (0 double-debits).
* **Semantic Memory:** On-device Qdrant vector memory collection for failure precedents.
* **Audit Ledger:** SHA-256 sequential hash chaining ensuring 100% cryptographic continuity.
    """


def _path_matches_prefixes(path: str, prefixes: tuple[str, ...]) -> bool:
    """Match request or route paths against directory-style or exact endpoint prefixes."""
    for prefix in prefixes:
        if prefix.endswith("/"):
            trimmed = prefix[:-1]
            if path == trimmed or path.startswith(prefix):
                return True
        elif path == prefix or path.startswith(f"{prefix}/"):
            return True
    return False


def _filter_router_excluding_prefixes(
    source_router: APIRouter,
    excluded_prefixes: tuple[str, ...],
) -> APIRouter:
    """Create a shallow router excluding routes whose paths match excluded_prefixes."""
    filtered = APIRouter(
        responses=dict(source_router.responses),
        default_response_class=source_router.default_response_class,
        redirect_slashes=source_router.redirect_slashes,
    )
    filtered.routes = [
        route
        for route in source_router.routes
        if not _path_matches_prefixes(getattr(route, "path", ""), excluded_prefixes)
    ]
    return filtered


_SITEMAP_URL_BLOCK = re.compile(r"<url>.*?</url>", re.S)
_SITEMAP_LASTMOD = re.compile(r"<lastmod>[^<]*</lastmod>")


_SITEMAP_DATE_CACHE: Dict[str, tuple] = {}


def _last_commit_date(target: str) -> Optional[str]:
    """Date of the last commit that touched ``target``, when git history is present."""
    import subprocess

    # The repo root is the frontend directory's parent: <repo>/frontend.
    repo_root = os.path.dirname(frontend_dir)
    try:
        completed = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", os.path.relpath(target, repo_root)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip()
    return value if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or "") else None


def _sitemap_lastmod_for(url: str, frontend_dir: str) -> Optional[str]:
    """Last-modified date of the file that actually serves ``url``.

    The sitemap used to carry one hand-typed date for every entry, which drifts
    from the pages it describes. Each entry now reports the last commit that
    touched its page file, falling back to the file's mtime where git history is
    not available. An entry with no matching file gets no <lastmod> at all
    rather than a guess.
    """
    path = url.split("://", 1)[-1]
    path = path.split("/", 1)[1] if "/" in path else ""
    slug = path.strip("/")
    if not slug:
        target = os.path.join(frontend_dir, "index.html")
    else:
        target = os.path.join(frontend_dir, "pages", f"{slug.split('/')[0]}.html")
    if not os.path.isfile(target):
        return None
    try:
        mtime = os.path.getmtime(target)
    except OSError:
        return None
    cached = _SITEMAP_DATE_CACHE.get(target)
    if cached and cached[0] == mtime:
        return cached[1]
    stamp = _last_commit_date(target) or time.strftime("%Y-%m-%d", time.gmtime(mtime))
    _SITEMAP_DATE_CACHE[target] = (mtime, stamp)
    return stamp


def _sitemap_with_real_lastmod(body: str, frontend_dir: str) -> str:
    def _rewrite_block(match: "re.Match[str]") -> str:
        block = match.group(0)
        loc = re.search(r"<loc>([^<]+)</loc>", block)
        if not loc:
            return block
        stamp = _sitemap_lastmod_for(loc.group(1).strip(), frontend_dir)
        if stamp is None:
            return _SITEMAP_LASTMOD.sub("", block)
        if _SITEMAP_LASTMOD.search(block):
            return _SITEMAP_LASTMOD.sub(f"<lastmod>{stamp}</lastmod>", block, count=1)
        return block.replace("</loc>", f"</loc>\n    <lastmod>{stamp}</lastmod>", 1)

    return _SITEMAP_URL_BLOCK.sub(_rewrite_block, body)


# Error codes the demo UI reads directly from a gated response.
_GATE_ERROR_CODES = frozenset({"AUTH_REQUIRED", "BROWSER_SESSION_ONLY"})


def _public_base_url(request: Request) -> str:
    """The scheme and host the page is actually being served from.

    Canonical links, og:url, robots.txt and the sitemap ship with
    CANONICAL_DOMAIN baked in, but the same build answers on the Render host
    too, and the antideploy domain currently serves an older build. A canonical
    that names a different host tells crawlers to index somewhere else, so the
    host is taken from the request. Local and test hosts keep the configured
    domain so local runs and the metadata tests stay stable.
    """
    host = (request.headers.get("host") or "").split(",")[0].strip()
    if not host or host.startswith(("localhost", "127.0.0.1", "0.0.0.0", "testserver")):
        return settings.CANONICAL_DOMAIN.rstrip("/")
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    if scheme not in ("http", "https"):
        scheme = "https"
    return f"{scheme}://{host}"


def _rewrite_public_host(text: str, request: Request) -> str:
    """Point the baked-in absolute URLs at the host serving this request."""
    canonical = settings.CANONICAL_DOMAIN.rstrip("/")
    base = _public_base_url(request)
    if base == canonical:
        return text
    return text.replace(canonical, base)


def _serve_seo_page(filename: str, request: Request):
    page_path = os.path.join(frontend_dir, "pages", filename)
    if os.path.exists(page_path):
        with open(page_path, "r", encoding="utf-8") as handle:
            body = _rewrite_public_host(handle.read(), request)
        body = stamp_asset_versions(body, frontend_dir)
        return HTMLResponse(body, headers={"Cache-Control": "public, max-age=3600"})
    raise HTTPException(status_code=404, detail=f"Page {filename} not found")


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    """Startup config validation, managed background daemons, and graceful resource shutdown."""
    active_settings = getattr(fastapi_app.state, "settings", settings)
    readiness_issues = active_settings.validate_production_readiness()
    for issue in readiness_issues:
        logger.warning(f"[STARTUP_CONFIG_CHECK] {issue}")

    if (
        active_settings.experimental_research_routes_enabled
        and not os.environ.get("PYTEST_CURRENT_TEST")
        and os.environ.get("OMNIREVIVE_DISABLE_DAEMONS", "0") != "1"
    ):
        try:
            from backend.app.agency_swarm import start_continuous_agency_swarm
            from backend.app.services.email_report_service import start_daily_10am_scheduler
            start_continuous_agency_swarm()
            start_daily_10am_scheduler()
        except Exception as exc:
            logger.warning(f"[LIFESPAN] Daemon startup skipped: {exc}")

    # Counters start from the ledger: a restart keeps the numbers, and only a
    # deploy, which replaces the disk, starts again from zero.
    try:
        from backend.app.audit_store import audit_store
        from backend.app.services.telemetry_service import seed_counters_from_ledger

        _boot_events = audit_store.get_events(limit=50000)
        seeded = seed_counters_from_ledger(_boot_events)
        log_system_event(
            "INFO",
            "Telemetry",
            "Counters seeded from the ledger: "
            f"{seeded['recovery_initiated_count']} recoveries initiated, "
            f"{seeded['payment_confirmed_count']} confirmed, "
            f"INR {seeded['payment_confirmed_gmv_inr']:,.2f} confirmed recovered",
        )
        # Record the boot in the ledger. Without this, "did the data survive the
        # last deploy" is a question nobody can answer from inside the service:
        # the log buffer only holds the current instance, and the counters say
        # nothing about how many times the process started.
        try:
            audit_store.record_event(
                trace_id="tr_boot",
                merchant_id="system",
                payment_id="instance_boot",
                event_type="deployment.boot",
                failure_class="NONE",
                decision={
                    "instance_started_at": time.time(),
                    "ledger_events_at_boot": len(_boot_events),
                    "counters_seeded": seeded,
                },
                policy_verdict="INFO",
                action_taken="BOOT",
                gateway_result={"status": "started"},
            )
        except Exception as _boot_exc:
            log_system_event("ERROR", "Telemetry", f"Could not record the boot: {type(_boot_exc).__name__}: {_boot_exc}")
    except Exception as exc:
        log_system_event("ERROR", "Telemetry", f"Could not seed counters from the ledger: {type(exc).__name__}: {exc}")

    # The retry worker: claims due rows from the SQLite queue and executes them.
    # It is a live poller over SQLite, so it must not run where the process is a
    # test run: a thread still polling while the suite tears its connections
    # down crashed the interpreter outright.
    worker_allowed = (
        os.environ.get("OMNIREVIVE_SKIP_RETRY_WORKER", "0") != "1"
        and os.environ.get("OMNIREVIVE_DISABLE_DAEMONS", "0") != "1"
    )
    if worker_allowed:
        try:
            import asyncio as _asyncio
            from backend.app.services.retry_scheduler import run_retry_worker

            fastapi_app.state.retry_worker_task = _asyncio.create_task(run_retry_worker())
        except Exception as exc:
            logger.warning(f"[LIFESPAN] Retry worker could not start: {exc}")

    # Seed the benchmark summary off the startup path: a deployment that has no
    # summary on disk comes up with a real measured run instead of "no run yet",
    # and readiness never waits for it. A summary already on disk is left alone.
    if os.environ.get("OMNIREVIVE_SKIP_BOOT_BENCHMARK", "0") != "1":
        try:
            import asyncio
            from backend.app.routes.benchmarks import seed_benchmark_summary_if_missing

            async def _seed_benchmark_safely():
                try:
                    await seed_benchmark_summary_if_missing()
                except Exception as exc:  # never let the seed break the process
                    logger.warning(f"[LIFESPAN] Boot benchmark seed skipped: {type(exc).__name__}: {exc}")

            asyncio.create_task(_seed_benchmark_safely())
        except Exception as exc:
            logger.warning(f"[LIFESPAN] Boot benchmark seed could not be scheduled: {exc}")

    yield

    try:
        if "backend.app.agency_swarm" in sys.modules:
            from backend.app.agency_swarm import stop_continuous_agency_swarm
            stop_continuous_agency_swarm()
        if "backend.app.services.email_report_service" in sys.modules:
            from backend.app.services.email_report_service import stop_daily_10am_scheduler
            stop_daily_10am_scheduler()
        from backend.app.security import close_all_db_connections, idempotency_store
        if getattr(idempotency_store, "redis_client", None):
            try:
                idempotency_store.redis_client.close()
            except Exception:
                pass
        closed = close_all_db_connections()
        logger.info(f"[LIFESPAN] Graceful shutdown complete (closed {closed} SQLite connections).")
    except Exception as exc:
        logger.warning(f"[LIFESPAN] Shutdown cleanup warning: {exc}")


def _register_static_and_seo_routes(fastapi_app: FastAPI) -> None:
    """Mount static asset directories, SEO landing pages, and dashboard root."""
    if os.path.exists(frontend_dir):
        fastapi_app.mount("/static", StaticFiles(directory=frontend_dir), name="static")
        assets_dir = os.path.join(frontend_dir, "assets")
        if os.path.exists(assets_dir):
            fastapi_app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    if os.path.exists(docs_dir):
        fastapi_app.mount("/docs-assets", StaticFiles(directory=docs_dir), name="docs_assets")

    @fastapi_app.get("/copilot_avatar.jpg")
    async def serve_copilot_avatar():
        img_path = os.path.join(frontend_dir, "assets", "copilot_avatar.jpg")
        if not os.path.exists(img_path):
            img_path = os.path.join(frontend_dir, "copilot_avatar.jpg")
        if os.path.exists(img_path):
            return FileResponse(img_path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})
        raise HTTPException(status_code=404, detail="Avatar image not found")

    @fastapi_app.get("/aws_logo.png")
    async def serve_aws_logo():
        img_path = os.path.join(frontend_dir, "assets", "aws_logo.png")
        if not os.path.exists(img_path):
            img_path = os.path.join(frontend_dir, "aws_logo.png")
        if os.path.exists(img_path):
            return FileResponse(img_path, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable"})
        raise HTTPException(status_code=404, detail="AWS logo image not found")

    @fastapi_app.get("/aws_logo.webp")
    async def serve_aws_logo_webp():
        """The same 444x353 mark as lossless WebP: 19.5 KB instead of 47.5 KB.

        The PNG route above stays as the onerror fallback in the markup.
        """
        img_path = os.path.join(frontend_dir, "assets", "aws_logo.webp")
        if not os.path.exists(img_path):
            img_path = os.path.join(frontend_dir, "aws_logo.webp")
        if os.path.exists(img_path):
            return FileResponse(img_path, media_type="image/webp", headers={"Cache-Control": "public, max-age=31536000, immutable"})
        raise HTTPException(status_code=404, detail="AWS logo image not found")

    @fastapi_app.get("/robots.txt")
    async def serve_robots(request: Request):
        robots_path = os.path.join(frontend_dir, "robots.txt")
        if os.path.exists(robots_path):
            with open(robots_path, "r", encoding="utf-8") as handle:
                body = _rewrite_public_host(handle.read(), request)
            return Response(content=body, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
        base = _public_base_url(request)
        return Response(content=f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", media_type="text/plain")

    @fastapi_app.get("/sitemap.xml")
    async def serve_sitemap(request: Request):
        sitemap_path = os.path.join(frontend_dir, "sitemap.xml")
        if os.path.exists(sitemap_path):
            with open(sitemap_path, "r", encoding="utf-8") as handle:
                body = _rewrite_public_host(handle.read(), request)
            body = _sitemap_with_real_lastmod(body, frontend_dir)
            return Response(content=body, media_type="application/xml; charset=utf-8", headers={"Cache-Control": "public, max-age=3600"})
        raise HTTPException(status_code=404, detail="Sitemap not found")

    @fastapi_app.get("/llms.txt")
    @fastapi_app.get("/.well-known/llms.txt")
    async def serve_llms_txt(request: Request):
        llms_path = os.path.join(frontend_dir, "llms.txt")
        if os.path.exists(llms_path):
            with open(llms_path, "r", encoding="utf-8") as handle:
                body = _rewrite_public_host(handle.read(), request)
            return Response(content=body, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
        raise HTTPException(status_code=404, detail="llms.txt not found")

    @fastapi_app.get("/llms-full.txt")
    async def serve_llms_full_txt():
        llms_full_path = os.path.join(frontend_dir, "llms-full.txt")
        if os.path.exists(llms_full_path):
            return FileResponse(llms_full_path, media_type="text/plain; charset=utf-8", headers={"Cache-Control": "public, max-age=86400"})
        raise HTTPException(status_code=404, detail="llms-full.txt not found")

    for route_path, filename in SEO_PAGE_ROUTES.items():
        async def _seo_endpoint(request: Request, page_file: str = filename):
            return _serve_seo_page(page_file, request)

        slug = route_path.lstrip("/").replace("-", "_")
        _seo_endpoint.__name__ = f"serve_{slug}"
        fastapi_app.get(route_path, response_class=HTMLResponse)(_seo_endpoint)

    @fastapi_app.get("/favicon.ico", include_in_schema=False)
    async def serve_favicon():
        svg = (
            "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
            "<rect width='32' height='32' rx='8' fill='%230c2340'/>"
            "<path d='M18 3L5 18h11l-2 11 13-15H16l2-14z' fill='%2338bdf8'/>"
            "</svg>"
        )
        return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @fastapi_app.get("/", response_class=HTMLResponse)
    async def serve_dashboard(request: Request):
        """Serves the OmniRevive-OS Universal Control Plane Dashboard."""
        frontend_path = os.path.join(frontend_dir, "index.html")
        if os.path.exists(frontend_path):
            with open(frontend_path, "r", encoding="utf-8") as f:
                html = _rewrite_public_host(f.read(), request)
            # Content-hash every /static/ reference so a new build gets a new URL.
            html = stamp_asset_versions(html, frontend_dir)
            return HTMLResponse(html, headers={"Cache-Control": "no-cache"})
        return "<h1>OmniRevive-OS Universal Control Plane Running</h1>"


def _register_core_routers(fastapi_app: FastAPI, expose_experimental: bool) -> None:
    """Mount core production routers, stripping experimental/streaming sub-routes when gated."""
    mounted_system = (
        system_router
        if expose_experimental
        else _filter_router_excluding_prefixes(system_router, EXPERIMENTAL_ROUTE_PREFIXES)
    )
    mounted_recovery = (
        recovery_router
        if expose_experimental
        else _filter_router_excluding_prefixes(recovery_router, EXPERIMENTAL_ROUTE_PREFIXES)
    )
    fastapi_app.include_router(mounted_system)
    fastapi_app.include_router(benchmarks_router)
    fastapi_app.include_router(mounted_recovery)
    fastapi_app.include_router(b2b_router)
    fastapi_app.include_router(communication_router)
    fastapi_app.include_router(audit_router)
    fastapi_app.include_router(telemetry_router)
    fastapi_app.include_router(copilot_router)
    fastapi_app.include_router(aws_router)
    fastapi_app.include_router(cfo_router)
    fastapi_app.include_router(memory_router)
    fastapi_app.include_router(gateways_router)
    fastapi_app.include_router(cloudflare_router)


def _register_experimental_showcase_routers(fastapi_app: FastAPI) -> None:
    """Lazily import and mount experimental research, evaluation, and streaming showcase routers."""
    from backend.app.routes.evaluation import router as evaluation_router
    from backend.app.routes.live_stream import router as live_stream_router
    from backend.app.routes.agency import router as agency_router

    fastapi_app.include_router(evaluation_router)
    fastapi_app.include_router(live_stream_router)
    fastapi_app.include_router(agency_router)


# --- Published spec must match the running API -------------------------------
# Auth is enforced inside the endpoints (auth_service.verify_request_auth), which
# OpenAPI cannot see, so the generated document used to declare 158 paths and no
# security at all while the API answered 401. The spec is derived from the code
# that actually enforces auth: any operation whose handler calls the auth service
# or the demo-session gate is published with the ApiKeyAuth requirement.
def _install_security_schema(fastapi_app: FastAPI) -> None:
    import inspect as _inspect

    from fastapi.openapi.utils import get_openapi as _get_openapi

    def _openapi():
        if fastapi_app.openapi_schema:
            return fastapi_app.openapi_schema
        schema = _get_openapi(
            title=fastapi_app.title,
            version=fastapi_app.version,
            description=fastapi_app.description,
            routes=fastapi_app.routes,
        )
        schemes = schema.setdefault("components", {}).setdefault("securitySchemes", {})
        schemes["ApiKeyAuth"] = {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": (
                "SRE or CFO API key. Sent as X-API-Key or Authorization: Bearer <key>. "
                "Without it the endpoint answers 401 in production; a deployment in "
                "safe demo mode answers anonymous requests, which is why the UI works "
                "without one."
            ),
        }
        schemes["MetricsToken"] = {
            "type": "apiKey",
            "in": "header",
            "name": "X-Metrics-Token",
            "description": "Prometheus scrape token, required when METRICS_TOKEN is set on the deployment.",
        }

        from fastapi.routing import iter_route_contexts as _iter_route_contexts

        paths = schema.get("paths", {})
        marked = 0
        public_paths = 0
        seen: set = set()
        for context in _iter_route_contexts(fastapi_app.routes):
            path = getattr(context, "path_format", "") or ""
            methods = getattr(context, "methods", None) or set()
            endpoint = getattr(context, "endpoint", None)
            if not path or not methods:
                continue
            try:
                source = _inspect.getsource(endpoint) if endpoint is not None else ""
            except (OSError, TypeError):
                source = ""
            # Two independent gates: the router-level dependency chain and an
            # explicit auth call inside the handler body.
            guarded = ("verify_request_auth" in source) or ("require_demo_session" in source)
            if not guarded:
                dependant = getattr(getattr(context, "original_route", None), "dependant", None)
                pending = [dependant] if dependant is not None else []
                while pending:
                    node = pending.pop()
                    for sub in getattr(node, "dependencies", None) or []:
                        name = getattr(getattr(sub, "call", None), "__name__", "")
                        if name in ("verify_request_auth", "require_demo_session"):
                            guarded = True
                        pending.append(sub)
            for method in methods:
                if (path, method.upper()) in seen:
                    continue
                operation = paths.get(path, {}).get(method.lower())
                if not operation:
                    continue
                seen.add((path, method.upper()))
                if path == "/metrics":
                    operation["security"] = [{"MetricsToken": []}]
                    marked += 1
                elif guarded:
                    operation["security"] = [{"ApiKeyAuth": []}]
                    marked += 1
                else:
                    operation["security"] = []
                    public_paths += 1
        schema.setdefault("info", {})["x-security-operations"] = marked
        schema.setdefault("info", {})["x-public-operations"] = public_paths
        fastapi_app.openapi_schema = schema
        return schema

    fastapi_app.openapi = _openapi



def create_app(app_settings: Optional[Settings] = None) -> FastAPI:
    """Build a FastAPI application configured for the given Settings profile."""
    resolved_settings = app_settings or settings
    expose_experimental = resolved_settings.experimental_research_routes_enabled
    openapi_tags = (
        TAGS_METADATA
        if expose_experimental
        else [t for t in TAGS_METADATA if t.get("name") != "AI Evaluation & Observability"]
    )

    fastapi_app = FastAPI(
        title="OmniRevive-OS API",
        lifespan=lifespan,
        description=_APP_DESCRIPTION,
        version=resolved_settings.APP_VERSION,
        openapi_tags=openapi_tags,
        contact={
            "name": "OmniRevive Core Engineering Team",
            "url": "https://github.com/Samrudh2006/Razorpay-Target-0.1percent-"
        },
        license_info={
            "name": "MIT",
            "url": "https://opensource.org/licenses/MIT"
        }
    )
    fastapi_app.state.settings = resolved_settings

    # Enterprise Security Headers Middleware (also gates experimental paths if toggled at runtime)
    @fastapi_app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-ID", "")
        if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", trace_id):
            # Reject oversized or odd client values so they cannot forge log lines.
            trace_id = f"tr_{uuid.uuid4().hex[:12]}"
        request.state.trace_id = trace_id

        active_settings = getattr(fastapi_app.state, "settings", resolved_settings)
        if not active_settings.experimental_research_routes_enabled and _path_matches_prefixes(
            request.url.path, EXPERIMENTAL_SHOWCASE_PREFIXES
        ):
            response = JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={
                    "success": False,
                    "error": {"code": "HTTP_404", "message": "Not Found"},
                    "trace_id": trace_id,
                    "timestamp": time.time(),
                },
            )
        else:
            response = await call_next(request)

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

        # Static assets were served without a cache policy, which Lighthouse
        # flagged: every visit re-downloaded the CSS and JS. Versioned query
        # strings (?v=) make a day of caching safe; the HTML stays short-lived.
        if request.url.path.startswith(("/static/", "/assets/", "/docs-assets/")):
            if "cache-control" not in {key.lower() for key in response.headers.keys()}:
                if request.url.path.endswith((".css", ".js", ".woff", ".woff2", ".svg")):
                    response.headers["Cache-Control"] = "public, max-age=86400"
                else:
                    response.headers["Cache-Control"] = "public, max-age=604800"

        csp_directives = [
            "default-src 'self'",
            # Inline handlers are gone: index.html's 241 attributes became data-inline
            # actions in js/inline-actions.js with one delegated listener, and the
            # remaining inline <script> blocks are static configuration only. Keep
            # 'unsafe-eval' out too; nothing calls eval or new Function.
            # No 'unsafe-inline' and no 'unsafe-eval'. Every handler is a data-inline
            # action in js/inline-actions.js, and every former inline <script> block is
            # now its own file, so nothing on the page needs an inline script.
            "script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://challenges.cloudflare.com https://static.cloudflareinsights.com",
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com data:",
            "img-src 'self' data: blob: https:",
            # Measured 2026-12-11: the app talks only to its own origin (relative
            # fetch plus one same-origin EventSource for the telemetry stream).
            # No WebSocket, no third-party API host. ws:/wss:/https: allowed any
            # host to receive data if a script were ever injected.
            # Cloudflare Web Analytics reports to cloudflareinsights.com; without
            # this the beacon loads and then silently fails to send.
            "connect-src 'self' https://cloudflareinsights.com",
            "frame-src 'self' https://challenges.cloudflare.com",
            "media-src 'self' blob: data:",
            # canvas-confetti renders through a blob worker; without worker-src
            # the browser refuses it and logs a CSP violation on every run.
            "worker-src 'self' blob:",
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

    @fastapi_app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        trace_id = getattr(request.state, "trace_id", f"tr_{uuid.uuid4().hex[:12]}")
        log_system_event("WARN", "HTTP", f"HTTP {exc.status_code}: {exc.detail}", trace_id=trace_id)
        if exc.status_code == 404 and "text/html" in request.headers.get("accept", "") and not request.url.path.startswith(("/api", "/v1", "/communication", "/agency")):
            _nf = os.path.join(frontend_dir, "404.html")
            if os.path.exists(_nf):
                return FileResponse(_nf, status_code=404, media_type="text/html; charset=utf-8", headers={"X-Trace-ID": trace_id})
        # Gate errors are read by visitor-facing JS, so their code and message sit
        # at the top level instead of nested one level down under error.message.
        if isinstance(exc.detail, dict) and exc.detail.get("error") in _GATE_ERROR_CODES:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "success": False,
                    "error": exc.detail["error"],
                    "message": exc.detail.get("message", ""),
                    "code": f"HTTP_{exc.status_code}",
                    "trace_id": trace_id,
                    "timestamp": time.time(),
                },
                headers={"X-Trace-ID": trace_id},
            )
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

    @fastapi_app.exception_handler(RequestValidationError)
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

    @fastapi_app.exception_handler(Exception)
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
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOWED_ORIGINS,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    fastapi_app.add_middleware(SlidingWindowRateLimiter)
    # Outermost: times every request (including 429s from the limiter) and records error-rate metrics
    fastapi_app.add_middleware(
        RequestResilienceMiddleware,
        timeout_seconds=resolved_settings.REQUEST_TIMEOUT_SECONDS,
    )
    fastapi_app.add_middleware(GZipMiddleware, minimum_size=500)

    _register_static_and_seo_routes(fastapi_app)
    _register_core_routers(fastapi_app, expose_experimental=expose_experimental)
    if expose_experimental:
        _register_experimental_showcase_routers(fastapi_app)
    else:
        logger.info("[STRICT_PROFILE] Experimental research & streaming showcase routers disabled.")

    _install_security_schema(fastapi_app)
    return fastapi_app


app = create_app(settings)
