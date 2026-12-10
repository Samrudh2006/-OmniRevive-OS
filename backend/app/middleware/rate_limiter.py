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

# Only addresses a platform proxy would use internally are skipped (NOT ip.is_private, which also covers
# documentation ranges such as 198.51.100.0/24).
_PROXY_NETWORKS = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7", "fe80::/10")]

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


def _trusted_edge_networks():
    """Proxy ranges whose X-Forwarded-For we trust: Cloudflare, plus anything
    named in TRUSTED_PROXY_CIDRS for a different edge."""
    networks = list(_CLOUDFLARE_NETWORKS)
    extra = os.environ.get("TRUSTED_PROXY_CIDRS", "")
    for chunk in extra.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            networks.append(ipaddress.ip_network(chunk, strict=False))
        except ValueError:
            continue
    return networks


_TRUSTED_EDGE = _trusted_edge_networks()

class SlidingWindowRateLimiter(BaseHTTPMiddleware):
    """
    Sliding-Window In-Memory Rate Limiting Middleware.
    Protects compute-intensive endpoints (simulation, copilot, batch upload, invoice mutation)
    from abuse, script storms, and accidental denial-of-service.
    """

    def __init__(self, app, default_rpm: int = 120, sensitive_rpm: int = 40):
        super().__init__(app)
        # If running in pytest test suite and using default params, raise ceiling to prevent cross-test 429 collisions
        if (os.environ.get("PYTEST_CURRENT_TEST") or getattr(settings, "TESTING", False)) and default_rpm == 120 and sensitive_rpm == 40:
            self.default_rpm = 10000
            self.sensitive_rpm = 5000
        else:
            self.default_rpm = default_rpm
            self.sensitive_rpm = sensitive_rpm
        # In-memory request timestamp store: {client_id: [(timestamp, is_sensitive)]}
        self._clients: Dict[str, List[Tuple[float, bool]]] = {}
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

        client = request.client
        client_ip = client.host if client else "127.0.0.1"

        # Only trust X-Forwarded-For if request originates from trusted local/proxy interfaces
        forwarded = request.headers.get("X-Forwarded-For")
        try:
            peer = ipaddress.ip_address(client_ip)
        except ValueError:
            peer = None
        peer_is_edge = bool(peer) and (
            any(peer in net for net in _PROXY_NETWORKS) or any(peer in net for net in _TRUSTED_EDGE)
        )
        if forwarded and peer_is_edge:
            # The LEFT side of X-Forwarded-For is client-controlled (an attacker can rotate it to dodge the limit).
            # Our proxy appends the address it actually saw on the RIGHT, so walk from the right and take the
            # first hop that is not a private/loopback proxy address.
            for hop in reversed([h.strip() for h in forwarded.split(",") if h.strip()]):
                try:
                    ip = ipaddress.ip_address(hop)
                except ValueError:
                    continue
                if any(ip in net for net in _PROXY_NETWORKS) or any(ip in net for net in _TRUSTED_EDGE):
                    continue
                return f"fwd_{ip}"

        return f"ip_{client_ip}"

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

        with self._lock:
            # Memory leak mitigation: prune stale client records if cache exceeds threshold
            if len(self._clients) > 1000:
                stale_keys = [k for k, h in self._clients.items() if not h or h[-1][0] <= window_start]
                for k in stale_keys:
                    del self._clients[k]

            history = self._clients.get(client_id, [])
            # Prune records older than 60s
            valid_history = [item for item in history if item[0] > window_start]

            # Count relevant requests in window
            relevant_count = sum(1 for item in valid_history if (not is_sensitive) or item[1])

            if relevant_count >= limit:
                retry_after = int(60.0 - (now - valid_history[0][0])) + 1
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(max(1, retry_after))},
                    content={
                        "success": False,
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": f"Rate limit of {limit} requests/minute exceeded for route. Retry in {retry_after}s.",
                            "limit_rpm": limit
                        },
                        "timestamp": now
                    }
                )

            valid_history.append((now, is_sensitive))
            self._clients[client_id] = valid_history

        response: Response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, limit - (relevant_count + 1)))
        return response
