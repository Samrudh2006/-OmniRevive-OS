"""A stranger can register, and only a correctly signed delivery counts.

Two properties, and the second is the one that matters:

  1. Registration issues a merchant id, an API key and a webhook secret, and the
     API key works immediately without anyone editing an environment variable.
  2. A capture is confirmed only when it arrives signed with that merchant's own
     secret. Unsigned, wrongly signed, or signed with another merchant's secret
     is refused, so a confirmed recovery cannot be forged by posting to the
     endpoint.
"""

import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import telemetry_service

client = TestClient(app)


def _register(name="Test Merchant"):
    res = client.post(
        "/api/v1/merchants/register",
        json={"name": name, "email": f"owner+{int(time.time() * 1000)}@example.com"},
    )
    assert res.status_code == 201, res.text
    return res.json()["data"]


def _capture_body(payment_id):
    return json.dumps(
        {
            "event": "payment.captured",
            "id": f"evt_cap_{payment_id}",
            "payload": {"payment": {"entity": {"id": payment_id, "amount": 250000, "currency": "INR"}}},
        }
    ).encode()


def _post(body, signature, merchant_id=None):
    headers = {"Content-Type": "application/json", "X-Razorpay-Event-Time": str(int(time.time()))}
    if signature is not None:
        headers["X-Razorpay-Signature"] = signature
    if merchant_id:
        headers["X-Merchant-Id"] = merchant_id
    return client.post("/api/v1/webhooks/razorpay", content=body, headers=headers)


def test_registration_issues_credentials_that_work_immediately():
    issued = _register()
    assert issued["merchant_id"].startswith("merch_")
    assert issued["api_key"].startswith("omk_")
    assert issued["webhook_secret"].startswith("whsec_")
    assert issued["webhook_url"].endswith("/api/v1/webhooks/razorpay")
    assert issued["show_key_once"] is True

    # The key works on a tenant-scoped read without any env change.
    res = client.get("/api/v1/audit/events", headers={"X-API-Key": issued["api_key"]}, params={"limit": 5})
    assert res.status_code == 200, res.text


def test_a_capture_signed_with_the_merchant_secret_is_confirmed():
    issued = _register()
    payment_id = f"pay_reg_capture_{int(time.time() * 1000)}"
    body = _capture_body(payment_id)
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()

    res = _post(body, signature)
    assert res.status_code == 202, res.text
    assert res.json()["data"]["status"] == "payment_confirmed"
    assert res.json()["data"]["merchant_id"] == issued["merchant_id"], "the delivery binds to its own merchant"


def test_an_unsigned_capture_is_refused():
    issued = _register()
    body = _capture_body(f"pay_unsigned_{int(time.time() * 1000)}")
    res = _post(body, None)
    assert res.status_code == 401
    assert "signature" in json.dumps(res.json()).lower()


def test_a_capture_signed_with_another_merchants_secret_is_refused():
    first = _register("First Merchant")
    second = _register("Second Merchant")
    body = _capture_body(f"pay_cross_{int(time.time() * 1000)}")
    wrong_signature = hmac.new(first["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()

    res = _post(body, wrong_signature, merchant_id=second["merchant_id"])
    assert res.status_code == 403, "a delivery signed by one merchant must not land in another's ledger"


def test_a_forged_signature_does_not_move_the_confirmed_count():
    issued = _register()
    with telemetry_service._STATS_LOCK:
        before = telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"]

    body = _capture_body(f"pay_forged_{int(time.time() * 1000)}")
    forged = hmac.new(b"not-the-merchants-secret", body, hashlib.sha256).hexdigest()
    res = _post(body, forged)
    assert res.status_code in (401, 403), res.text

    with telemetry_service._STATS_LOCK:
        after = telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"]
    assert after == before, "a refused delivery must not count as a recovery"
