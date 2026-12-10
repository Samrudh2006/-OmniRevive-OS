"""Behind Cloudflare every visitor must not share one rate-limit bucket."""
from starlette.requests import Request

from backend.app.middleware.rate_limiter import SlidingWindowRateLimiter, _TRUSTED_EDGE


def _request(peer: str, forwarded: str = None) -> Request:
    headers = []
    if forwarded:
        headers.append((b"x-forwarded-for", forwarded.encode()))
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
    return SlidingWindowRateLimiter(app=None, default_rpm=120, sensitive_rpm=40)


def test_cloudflare_ranges_are_trusted_edges():
    assert _TRUSTED_EDGE, "no trusted edge ranges configured"
    assert any(str(net) == "104.16.0.0/13" for net in _TRUSTED_EDGE)


def test_visitors_behind_cloudflare_get_their_own_bucket():
    limiter = _limiter()
    one = limiter._get_client_id(_request("104.16.5.9", "203.0.113.7"))
    two = limiter._get_client_id(_request("104.16.5.9", "198.51.100.42"))
    assert one.startswith("fwd_") and two.startswith("fwd_")
    assert one != two, "two visitors from one Cloudflare address must not share a bucket"


def test_a_direct_client_cannot_spoof_forwarded_for():
    limiter = _limiter()
    client_id = limiter._get_client_id(_request("203.0.113.7", "1.2.3.4"))
    assert client_id == "ip_203.0.113.7", client_id


def test_cloudflare_hop_itself_is_skipped_when_walking_the_chain():
    limiter = _limiter()
    client_id = limiter._get_client_id(_request("104.16.5.9", "203.0.113.7, 104.16.5.9"))
    assert client_id == "fwd_203.0.113.7", client_id


def test_cloudflare_connecting_ip_wins_over_forwarded_for():
    limiter = _limiter()
    req = _request("104.16.5.9", "198.51.100.1")
    req.scope["headers"] = [
        (b"x-forwarded-for", b"198.51.100.1"),
        (b"cf-connecting-ip", b"203.0.113.7"),
    ]
    assert limiter._get_client_id(req) == "cf_203.0.113.7"


def _client(default_rpm: int):
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    app = FastAPI()

    @app.get("/api/v1/dashboard/summary")
    def summary():
        return {"ok": True}

    app.add_middleware(SlidingWindowRateLimiter, default_rpm=default_rpm, sensitive_rpm=default_rpm)
    return TestClient(app)


def test_rotating_forwarded_for_still_hits_the_per_connection_ceiling():
    """A client key taken from a header can be rotated; the socket ceiling must hold."""
    client = _client(default_rpm=5)  # peer ceiling defaults to 4x this
    statuses = [
        client.get(
            "/api/v1/dashboard/summary",
            headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
        ).status_code
        for i in range(25)
    ]
    assert statuses.count(200) <= 20, statuses
    assert 429 in statuses, statuses
    assert statuses[0] == 200
