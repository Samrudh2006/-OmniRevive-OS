"""Signed demo-session tokens for the browser demo surface.

A browser calls ``GET /api/v1/session/demo`` and receives a short-lived signed
cookie.  Routes that must not be driven by an arbitrary script can depend on
``require_demo_session``: it accepts that cookie (actor ``demo_session``) or an
API key in ``X-API-Key`` / ``Authorization: Bearer`` (actor ``api_key``) and
rejects everything else with 401 ``AUTH_REQUIRED``.

The token is a compact HMAC-SHA256 signed JSON payload.  The signing secret is
``DEMO_SESSION_SECRET`` when the deployment sets it; otherwise a random
per-process secret is generated at import, so tokens never survive a restart
and nothing is guessable from the repository.

Nothing depends on ``require_demo_session`` yet: route gating is a separate,
reviewed change.  This module and its endpoint are additive.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request

from backend.app.config import settings

COOKIE_NAME = "omnirevive_demo_session"
SESSION_TTL_SECONDS = int(os.getenv("DEMO_SESSION_TTL_SECONDS", "7200"))
ACTOR_DEMO_SESSION = "demo_session"
ACTOR_API_KEY = "api_key"
ACTOR_GATE_DISABLED = "gate_disabled"

# Accepted browser navigation contexts for issuing a session.  "none" is a
# direct address-bar load; "same-origin" is a fetch from a page we served.
_BROWSER_FETCH_SITES = frozenset({"same-origin", "none"})

_PROCESS_SECRET = secrets.token_bytes(32)


def _secret() -> bytes:
    configured = os.getenv("DEMO_SESSION_SECRET", "").strip()
    if configured:
        return configured.encode("utf-8")
    return _PROCESS_SECRET


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(payload_segment: str) -> str:
    digest = hmac.new(_secret(), payload_segment.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)


def issue(now: Optional[float] = None, ttl_seconds: Optional[int] = None) -> str:
    """Return a signed demo-session token valid for ``ttl_seconds``."""
    issued_at = int(now if now is not None else time.time())
    ttl = SESSION_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
    payload = {"v": 1, "iat": issued_at, "exp": issued_at + ttl, "nonce": secrets.token_hex(8)}
    segment = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{segment}.{_sign(segment)}"


def verify(token: Optional[str], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Return the decoded payload when ``token`` is intact and unexpired, else None."""
    if not token or token.count(".") != 1:
        return None
    segment, signature = token.split(".", 1)
    if not hmac.compare_digest(signature, _sign(segment)):
        return None
    try:
        payload = json.loads(_b64decode(segment))
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("v") != 1:
        return None
    expires_at = payload.get("exp")
    if not isinstance(expires_at, int):
        return None
    if (now if now is not None else time.time()) >= expires_at:
        return None
    return payload


def is_browser_request(request: Request) -> bool:
    """True when the request carries a browser navigation/fetch context header.

    Scripts and curl send no ``Sec-Fetch-Site``; browsers always do.  Issuing a
    session only for browser contexts keeps the demo clickable for a judge
    without handing tokens to automated clients.
    """
    site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    return site in _BROWSER_FETCH_SITES


def _api_key_from(request: Request) -> Optional[str]:
    supplied = (request.headers.get("x-api-key") or "").strip()
    if supplied:
        return supplied
    authorization = (request.headers.get("authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def actor_for_request(request: Request) -> Optional[str]:
    """Return the actor stamp for an authorized request, or None."""
    if verify(request.cookies.get(COOKIE_NAME)):
        return ACTOR_DEMO_SESSION
    expected_key = os.getenv("API_AUTH_KEY", "").strip()
    supplied_key = _api_key_from(request)
    if expected_key and supplied_key and hmac.compare_digest(supplied_key, expected_key):
        return ACTOR_API_KEY
    return None


def require_demo_session(request: Request) -> str:
    """FastAPI dependency: authorize a gated route and return its actor stamp."""
    if not settings.REQUIRE_DEMO_SESSION:
        return ACTOR_GATE_DISABLED
    actor = actor_for_request(request)
    if actor is None:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "AUTH_REQUIRED",
                "message": (
                    "This action needs an operator session. Open the app in a browser "
                    "(it obtains one automatically) or send a valid X-API-Key."
                ),
            },
        )
    return actor
