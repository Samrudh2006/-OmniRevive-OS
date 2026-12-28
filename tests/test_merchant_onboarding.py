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


def test_a_test_delivery_is_counted_apart_from_a_real_recovery():
    issued = _register("Test Delivery Merchant")
    with telemetry_service._STATS_LOCK:
        real_before = telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"]
        test_before = telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_test_count"]

    body = _capture_body(f"pay_testkind_{int(time.time() * 1000)}")
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
    res = _post(body, signature)
    assert res.status_code == 202, res.text
    assert res.json()["data"]["delivery_kind"] == "TEST"

    with telemetry_service._STATS_LOCK:
        assert telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"] == real_before, (
            "a test delivery must not be counted as a recovery"
        )
        assert telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_test_count"] == test_before + 1

    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert kpis["payment_confirmed_test_count"] >= 1
    assert kpis["payment_confirmed_count"] == real_before


def test_the_rate_label_says_which_fact_is_missing():
    from backend.app.services.telemetry_service import LIVE_TELEMETRY_STATS

    with telemetry_service._STATS_LOCK:
        LIVE_TELEMETRY_STATS["recovery_initiated_count"] = 0
        LIVE_TELEMETRY_STATS["payment_confirmed_count"] = 0
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert kpis["net_recovery_rate"] == "unavailable (no recoveries initiated yet)"

    with telemetry_service._STATS_LOCK:
        LIVE_TELEMETRY_STATS["payment_confirmed_count"] = 1
    kpis = client.get("/api/v1/dashboard/summary").json()["data"]["kpis"]
    assert "0 recoveries initiated" in kpis["net_recovery_rate"], (
        "a capture with no initiated record is an anomaly, not missing data"
    )
    assert kpis["unmatched_captures"] >= 1


def test_only_an_operator_can_promote_a_merchant_to_live(monkeypatch):
    from backend.app.config import settings
    from backend.app.services.merchant_registry import merchant_registry

    issued = _register("Promotion Merchant")
    assert merchant_registry.is_test_merchant(issued["merchant_id"]) is True

    # No credential at all must be refused, even in demo mode: demo mode lets a
    # browser call many routes, and promoting into the real numbers is not one.
    anonymous = client.post(f"/api/v1/merchants/{issued['merchant_id']}/activate")
    assert anonymous.status_code in (401, 403), anonymous.text
    assert merchant_registry.is_test_merchant(issued["merchant_id"]) is True

    # A merchant cannot promote itself: its own key is not the operator credential.
    self_promotion = client.post(
        f"/api/v1/merchants/{issued['merchant_id']}/activate",
        headers={"X-API-Key": issued["api_key"]},
    )
    assert self_promotion.status_code in (401, 403)
    assert merchant_registry.is_test_merchant(issued["merchant_id"]) is True

    monkeypatch.setattr(settings, "CFO_AUTH_KEY", "operator-cfo-key-for-this-test")
    promoted = client.post(
        f"/api/v1/merchants/{issued['merchant_id']}/activate",
        headers={"X-API-Key": "operator-cfo-key-for-this-test"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["data"]["is_test_merchant"] is False
    assert merchant_registry.is_test_merchant(issued["merchant_id"]) is False

    # And now a delivery from that merchant counts as a real recovery.
    with telemetry_service._STATS_LOCK:
        real_before = telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"]
    body = _capture_body(f"pay_live_merchant_{int(time.time() * 1000)}")
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
    res = _post(body, signature)
    assert res.status_code == 202, res.text
    assert res.json()["data"]["delivery_kind"] == "REAL"
    with telemetry_service._STATS_LOCK:
        assert telemetry_service.LIVE_TELEMETRY_STATS["payment_confirmed_count"] == real_before + 1


def test_a_merchant_reads_only_its_own_counts():
    first = _register("Summary A")
    second = _register("Summary B")

    for merchant, tag in ((first, "a"), (second, "b")):
        body = _capture_body(f"pay_summary_{tag}_{int(time.time() * 1000)}")
        signature = hmac.new(merchant["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
        assert _post(body, signature).status_code == 202

    mine = client.get("/api/v1/merchants/me/summary", headers={"X-API-Key": first["api_key"]})
    assert mine.status_code == 200, mine.text
    data = mine.json()["data"]
    assert data["merchant_id"] == first["merchant_id"]
    assert data["test_traffic"]["confirmed"] >= 1
    assert data["payment_confirmed_count"] == 0, "a test merchant's captures are not real recoveries"
    assert data["confirmed_recovery_rate_pct"] is None, "no initiated recoveries means no rate"

    anonymous = client.get("/api/v1/merchants/me/summary")
    assert anonymous.status_code in (401, 403)


def test_a_merchant_sees_its_own_recent_deliveries():
    issued = _register("Deliveries Merchant")
    payment_id = f"pay_delivery_{int(time.time() * 1000)}"
    body = _capture_body(payment_id)
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
    assert _post(body, signature).status_code == 202

    res = client.get("/api/v1/merchants/me/deliveries", headers={"X-API-Key": issued["api_key"]}, params={"limit": 10})
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["merchant_id"] == issued["merchant_id"]
    assert data["count"] >= 1
    row = data["deliveries"][0]
    assert row["payment_id"] == payment_id
    assert row["event_type"] == "payment.captured"
    assert row["delivery_kind"] == "TEST"
    assert row["recorded_at"].endswith("IST")

    anonymous = client.get("/api/v1/merchants/me/deliveries")
    assert anonymous.status_code in (401, 403)


def test_a_test_merchants_failure_is_stamped_and_counted_as_test():
    """The failure path must carry the same TEST stamp as a capture.

    Walking the onboarding path as a stranger found this: a test merchant's
    payment.failed landed with no delivery_kind, so its own summary reported one
    real recovery initiated and a 0.0% rate - a test failure sitting in the real
    denominator.
    """
    issued = _register("Failure Stamp")
    payment_id = f"pay_failurestamp_{int(time.time() * 1000)}"
    body = json.dumps(
        {
            "event": "payment.failed",
            "id": f"evt_{payment_id}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "amount": 149900,
                        "currency": "INR",
                        "status": "failed",
                        "error_code": "GATEWAY_TIMEOUT",
                    }
                }
            },
        }
    ).encode()
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
    res = _post(body, signature)
    assert res.status_code == 202, res.text

    deliveries = client.get(
        "/api/v1/merchants/me/deliveries", headers={"X-API-Key": issued["api_key"]}, params={"limit": 5}
    ).json()["data"]["deliveries"]
    row = next(d for d in deliveries if d["payment_id"] == payment_id)
    assert row["delivery_kind"] == "TEST", "a test merchant's failure must be stamped too"

    summary = client.get(
        "/api/v1/merchants/me/summary", headers={"X-API-Key": issued["api_key"]}
    ).json()["data"]
    assert summary["recovery_initiated_count"] == 0, "a test failure is not a real recovery initiated"
    assert summary["test_traffic"]["recoveries_initiated"] >= 1
    assert summary["confirmed_recovery_rate_pct"] is None


def test_registration_returns_an_https_webhook_url_behind_a_proxy():
    res = client.post(
        "/api/v1/merchants/register",
        json={"name": "Proxy Merchant", "email": f"proxy+{int(time.time() * 1000)}@example.com"},
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "omnirevive-os.onrender.com"},
    )
    assert res.status_code == 201
    assert res.json()["data"]["webhook_url"] == "https://omnirevive-os.onrender.com/api/v1/webhooks/razorpay"


def test_a_merchant_can_see_the_recovery_it_queued():
    """The queue is visible to the merchant, not only inside the deployment.

    A stranger who connects a test payment sees a decision and then nothing
    until the retry fires. Walking the onboarding path showed that gap: the
    retry was queued with a due time the merchant could not read anywhere.
    """
    issued = _register("Queue Viewer")
    payment_id = f"pay_queued_{int(time.time() * 1000)}"
    body = json.dumps(
        {
            "event": "payment.failed",
            "id": f"evt_{payment_id}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "amount": 199900,
                        "currency": "INR",
                        "status": "failed",
                        "error_code": "GATEWAY_TIMEOUT",
                    }
                }
            },
        }
    ).encode()
    signature = hmac.new(issued["webhook_secret"].encode(), body, hashlib.sha256).hexdigest()
    assert _post(body, signature).status_code == 202

    res = client.get("/api/v1/merchants/me/retries", headers={"X-API-Key": issued["api_key"]})
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    row = next(r for r in data["retries"] if r["payment_id"] == payment_id)
    assert row["status"] in ("PENDING", "CLAIMED")
    assert row["delivery_kind"] == "TEST"
    assert row["due_at"] and row["due_at"].endswith("IST")
    assert row["amount_inr"] == 1999.0
    assert data["pending_count"] >= 1

    summary = client.get("/api/v1/merchants/me/summary", headers={"X-API-Key": issued["api_key"]}).json()["data"]
    assert summary["pending_retries"] >= 1

    # Another merchant does not see it.
    other = _register("Other Merchant")
    theirs = client.get("/api/v1/merchants/me/retries", headers={"X-API-Key": other["api_key"]}).json()["data"]
    assert all(r["payment_id"] != payment_id for r in theirs["retries"])

    anonymous = client.get("/api/v1/merchants/me/retries")
    assert anonymous.status_code in (401, 403)


def test_the_page_can_register_a_merchant_without_a_terminal():
    """A stranger in a browser needs a form, not only a curl command.

    The Start section offered a curl one-liner and a box to paste an existing
    key. Someone without a terminal could read the page and still not sign up.
    """
    from pathlib import Path

    html = (Path(__file__).resolve().parent.parent / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="merchant-signup-form"' in html
    assert 'id="merchant-signup-name"' in html
    assert 'id="merchant-signup-email"' in html
    assert 'id="merchant-signup-result"' in html
    # The queued-retry panel the merchant's own view fills in.
    assert 'id="merchant-key-retries"' in html
    # The page's CSP allows same-origin scripts only, so the form's behaviour
    # has to live in a file the page loads rather than inline in the markup.
    assert 'src="/static/js/merchant-signup.js"' in html
    signup = (Path(__file__).resolve().parent.parent / "frontend" / "js" / "merchant-signup.js").read_text(encoding="utf-8")
    assert '"/api/v1/merchants/register"' in signup
    assert "localStorage" not in signup and "sessionStorage" not in signup, "the issued key must not be persisted"
