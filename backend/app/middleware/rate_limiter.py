import os
import time
import hmac
import hashlib
import ipaddress
import threading
from typing import Dict, List, Tuple
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response, JSONResponse
from backend.app.config import settings

# Cloudflare's published ranges (cloudflare.com/ips-v4 and ips-v6, read 10 Dec
# 2026). Without these the app sees Cloudflare's own address as the client, so
# every visitor shares one bucket and the whole site hits the ceiling together.
_CLOUDFLARE_NETWORKS = [ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32",
)]


def _edge_client_ip(request: Request):
    """The client address Cloudflare itself wrote, or None when the request did
    not arrive from a Cloudflare edge."""
    client = request.client
    if not client:
        return None
    try:
        peer = ipaddress.ip_address(client.host)
    except ValueError:
        return None
    if not any(peer in net for net in _CLOUDFLARE_NETWORKS):
        return None
    cf_client = (request.headers.get("CF-Connecting-IP") or "").strip()
    if not cf_client:
        return None
    try:
        return ipaddress.ip_address(cf_client)
    except ValueError:
        return None



class SlidingWindowRateLimiter(BaseHTTPMiddleware):
    """
    Sliding-Window In-Memory Rate Limiting Middleware.
    Protects compute-intensive endpoints (simulation, copilot, batch upload, invoice mutation)
    from abuse, script storms, and accidental denial-of-service.
    """

    def __init__(self, app, default_rpm: int = 600, sensitive_rpm: int = 120):
        super().__init__(app)
        # The ceiling is sized for total site traffic, not one visitor. On a host
        # whose proxy hides the visitor's address (Render hands every request to
        # the app from 127.0.0.1 and passes client headers through unchecked)
        # every visitor shares this one bucket, so a per-visitor number would 429
        # real people. The proper fix is Cloudflare in front, where
        # CF-Connecting-IP gives each visitor their own bucket and the numbers
        # here stop being a site-wide budget.
        # If running in pytest test suite and using default params, raise ceiling to prevent cross-test 429 collisions
        if (os.environ.get("PYTEST_CURRENT_TEST") or getattr(settings, "TESTING", False)) and default_rpm == 600 and sensitive_rpm == 120:
            self.default_rpm = 10000
            self.sensitive_rpm = 5000
        else:
            self.default_rpm = default_rpm
            self.sensitive_rpm = sensitive_rpm
        # In-memory request timestamp store: {client_id: [(timestamp, is_sensitive)]}
        self._clients: Dict[str, List[Tuple[float, bool]]] = {}
        # Coarse per-connection bucket: {peer_id: [(timestamp, is_sensitive)]}.
        # A client key taken from a header can be rotated, so this second bucket
        # caps everything arriving from one socket address.
        self._peers: Dict[str, List[Tuple[float, bool]]] = {}
        self._lock = threading.Lock()

    def _get_client_id(self, request: Request) -> str:
        # Prioritize authenticated client ID / API key only if it matches configured secrets
        api_key = request.headers.get("X-API-Key")
        if api_key:
            api_key_clean = api_key.strip()
            sre_key = settings.API_AUTH_KEY
            cfo_key = settings.CFO_AUTH_KEY
            if hmac.compare_digest(api_key_clean.encode("utf-8"), sre_key.encode("utf-8")) or hmac.compare_digest(api_key_clean.encode("utf-8"), cfo_key.encode("utf-8")):
                return f"key_{hashlib.sha256(api_key_clean.encode('utf-8')).hexdigest()[:12]}"

        # The client key never comes from a client-supplied header. Behind
        # Cloudflare the edge writes CF-Connecting-IP itself, one value per
        # request that the client cannot set, so that is the visitor. Everywhere
        # else - including a host whose proxy passes X-Forwarded-For straight
        # through, as Render does - the key is the socket address, which a client
        # cannot rotate. X-Forwarded-For is never used for the key: measured on
        # the deployed build, six requests with six distinct values got six fresh
        # buckets (remaining 119 every time).
        edge_client = _edge_client_ip(request)
        if edge_client:
            return f"cf_{edge_client}"
        client = request.client
        return f"ip_{client.host if client else 'unknown'}"

    def _peer_ceiling_applies(self, request: Request) -> bool:
        """The coarse per-connection ceiling covers a shared address that carries
        several visitors (a proxy, a NAT). Behind Cloudflare the edge supplies
        CF-Connecting-IP, which cannot be rotated, and one edge address
        legitimately carries many visitors, so the ceiling stays off there."""
        return not _edge_client_ip(request)

    def _peer_id(self, request: Request) -> str:
        client = request.client
        return f"peer_{client.host if client else 'unknown'}"

    def _is_sensitive_route(self, path: str) -> bool:
        sensitive_prefixes = [
            "/api/v1/simulate/",
            "/api/v1/copilot/chat",
            "/api/v1/recovery/batch-",
            "/api/v1/b2b/voice/turn",
            "/api/v1/invoices/",
            "/api/v1/benchmark/run"
        ]
        return any(path.startswith(prefix) for prefix in sensitive_prefixes)

    async def dispatch(self, request: Request, call_next):
        # Exclude static assets and health checks from rate limiting
        path = request.url.path
        if path.startswith("/static") or path.startswith("/assets") or path in ["/health", "/api/v1/health", "/health/ready", "/api/v1/health/ready", "/metrics", "/"]:
            return await call_next(request)

        client_id = self._get_client_id(request)
        is_sensitive = self._is_sensitive_route(path)
        limit = self.sensitive_rpm if is_sensitive else self.default_rpm
        now = time.time()
        window_start = now - 60.0  # 1-minute sliding window

        # One socket address may carry several clients (a NAT, or a header
        # rotation), so it also gets a coarse ceiling above the per-client one.
        peer_id = self._peer_id(request)
        peer_limit = limit * max(1, int(os.environ.get("PEER_RPM_MULTIPLIER", "4") or 4))
        buckets = [(self._clients, client_id, limit)]
        if self._peer_ceiling_applies(request):
            buckets.append((self._peers, peer_id, peer_limit))

        with self._lock:
            # Memory leak mitigation: prune stale client records if cache exceeds threshold
            for store in (self._clients, self._peers):
                if len(store) > 1000:
                    stale_keys = [k for k, h in store.items() if not h or h[-1][0] <= window_start]
                    for k in stale_keys:
                        del store[k]

            denied_limit = 0
            relevant_count = 0
            valid_history = []
            for store, key, cap in buckets:
                history = store.get(key, [])
                # Prune records older than 60s
                valid_history = [item for item in history if item[0] > window_start]
                # Count relevant requests in window
                relevant_count = sum(1 for item in valid_history if (not is_sensitive) or item[1])
                if relevant_count >= cap:
                    denied_limit = cap
                    break
                valid_history.append((now, is_sensitive))
                store[key] = valid_history

            if denied_limit:
                retry_after = int(60.0 - (now - valid_history[0][0])) + 1
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(max(1, retry_after))},
                    content={
                        "success": False,
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": f"Rate limit of {denied_limit} requests/minute exceeded for route. Retry in {retry_after}s.",
                            "limit_rpm": denied_limit
                        },
                        "timestamp": now
                    }
                )

        response: Response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, limit - (relevant_count + 1)))
        return response
