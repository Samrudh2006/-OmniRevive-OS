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
