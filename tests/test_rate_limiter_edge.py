"""The rate limiter's client key must not come from a client-supplied header."""
from starlette.requests import Request

from backend.app.middleware.rate_limiter import (
    SlidingWindowRateLimiter,
    _CLOUDFLARE_NETWORKS,
)


def _request(peer: str, forwarded: str = None, cf_connecting_ip: str = None) -> Request:
    headers = []
    if forwarded:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    if cf_connecting_ip:
        headers.append((b"cf-connecting-ip", cf_connecting_ip.encode()))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/dashboard/summary",
        "headers": headers,
        "client": (peer, 12345),
        "scheme": "https",
        "query_string": b"",
        "server": ("testserver", 443),
    }
    return Request(scope)


def _limiter() -> SlidingWindowRateLimiter:
    return SlidingWindowRateLimiter(app=None, default_rpm=600, sensitive_rpm=120)


def test_cloudflare_ranges_are_configured():
    assert any(str(net) == "104.16.0.0/13" for net in _CLOUDFLARE_NETWORKS)


def test_cloudflare_connecting_ip_is_the_visitor():
    limiter = _limiter()
    one = limiter._get_client_id(_request("104.16.5.9", cf_connecting_ip="203.0.113.7"))
    two = limiter._get_client_id(_request("104.16.5.9", cf_connecting_ip="198.51.100.42"))
    assert one == "cf_203.0.113.7"
    assert two == "cf_198.51.100.42"


def test_cloudflare_connecting_ip_wins_over_forwarded_for():
    limiter = _limiter()
    req = _request("104.16.5.9", forwarded="198.51.100.1", cf_connecting_ip="203.0.113.7")
    assert limiter._get_client_id(req) == "cf_203.0.113.7"


def test_forwarded_for_never_decides_the_key():
    """A client-supplied header must not buy a fresh bucket."""
    limiter = _limiter()
    ids = {
        limiter._get_client_id(_request("203.0.113.7", forwarded=f"198.51.100.{i}"))
        for i in range(1, 7)
    }
    assert ids == {"ip_203.0.113.7"}, ids


def test_private_peer_ignores_forwarded_for_too():
    """Render passes X-Forwarded-For through unchanged; the socket address decides."""
    limiter = _limiter()
    ids = {
        limiter._get_client_id(_request("10.0.5.9", forwarded=f"198.51.100.{i}"))
        for i in range(1, 7)
    }
    assert ids == {"ip_10.0.5.9"}, ids


def test_cloudflare_peer_without_connecting_ip_falls_back_to_the_socket():
    limiter = _limiter()
    req = _request("104.16.5.9", forwarded="198.51.100.1")
    assert limiter._get_client_id(req) == "ip_104.16.5.9"


def _client(default_rpm: int):
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    app = FastAPI()

    @app.get("/api/v1/dashboard/summary")
    def summary():
        return {"ok": True}

    app.add_middleware(SlidingWindowRateLimiter, default_rpm=default_rpm, sensitive_rpm=default_rpm)
    return TestClient(app)


def test_rotating_forwarded_for_does_not_reset_the_bucket():
    client = _client(default_rpm=5)
    responses = [
        client.get(
            "/api/v1/dashboard/summary",
            headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
        )
        for i in range(8)
    ]
    statuses = [r.status_code for r in responses]
    assert statuses[:5] == [200] * 5, statuses
    assert statuses[5:] == [429] * 3, statuses
    remaining = [r.headers.get("x-ratelimit-remaining") for r in responses[:5]]
    assert remaining == ["4", "3", "2", "1", "0"], remaining


def test_per_connection_ceiling_still_applies():
    """A shared address carrying many visitors keeps its coarse ceiling."""
    client = _client(default_rpm=5)
    statuses = [
        client.get(
            "/api/v1/dashboard/summary",
            headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
        ).status_code
        for i in range(25)
    ]
    assert 429 in statuses, statuses
    assert statuses[0] == 200
