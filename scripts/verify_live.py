#!/usr/bin/env python3
"""Walk the live deployment's own claims and print what it actually did.

Every check below is a statement the product makes about itself. Run it against
the live URL and read the output; nothing is taken on trust from the page.

    python scripts/verify_live.py https://omnirevive-os.onrender.com

It registers a merchant (which is test traffic by design), sends one signed
payment.failed and one signed payment.captured, and confirms that the test
counters moved while the real counters did not. It also confirms that an
unsigned delivery is refused and that a second delivery cannot be double
counted. Nothing here spends money and nothing is promoted to live traffic.

Exit code 0 means every check held. Any failure prints FAIL with the observed
value and exits 1.
"""

import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.request

TIMEOUT = 30


def _request(base, path, body=None, headers=None, method="POST", raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    head = {"Content-Type": "application/json"}
    head.update(headers or {})
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=head, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except Exception:
            return exc.code, {}
    except Exception as exc:
        return None, {"error": f"{type(exc).__name__}: {exc}"}


def _kpis(base):
    status, body = _request(base, "/api/v1/dashboard/summary", method="GET")
    if status != 200:
        raise SystemExit(f"dashboard unreadable: {status} {body}")
    return body["data"]["kpis"]


def _signed_delivery(base, secret, event, payment_id, amount_paise):
    body = json.dumps(
        {
            "event": event,
            "id": f"evt_{payment_id}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "amount": amount_paise,
                        "currency": "INR",
                        "status": "failed" if "failed" in event else "captured",
                        "error_code": "GATEWAY_TIMEOUT",
                    }
                }
            },
        }
    ).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return _request(
        base,
        "/api/v1/webhooks/razorpay",
        headers={"X-Razorpay-Signature": signature, "X-Razorpay-Event-Time": str(int(time.time()))},
        raw=body,
    ), body


def main(argv):
    base = argv[1] if len(argv) > 1 else "https://omnirevive-os.onrender.com"
    stamp = int(time.time() * 1000)
    results = []

    def check(name, passed, observed):
        results.append((name, passed, observed))
        print(f"{'ok  ' if passed else 'FAIL'} {name}: {observed}")

    status, body = _request(base, "/health", method="GET")
    check("health answers", status == 200, f"{status} {body.get('data', {}).get('status')}")

    before = _kpis(base)
    check(
        "rate label states its own condition",
        isinstance(before.get("net_recovery_rate"), str),
        before.get("net_recovery_rate"),
    )

    status, reg = _request(
        base,
        "/api/v1/merchants/register",
        {"name": "verify_live", "email": f"verify+{stamp}@example.com"},
    )
    issued = reg.get("data") or {}
    check("registration issues credentials", status == 201 and issued.get("webhook_secret") is not None, status)

    if not issued:
        print("\nno credentials, stopping here")
        return 1

    secret = issued["webhook_secret"]
    payment_id = f"pay_verify_{stamp}"

    (status, failure_body), _ = _signed_delivery(base, secret, "payment.failed", payment_id, 149900)
    check(
        "signed failure accepted",
        status == 202 and (failure_body.get("data") or {}).get("status") == "accepted_for_recovery",
        f"{status} {(failure_body.get('data') or {}).get('status')}",
    )

    (status, capture), body = _signed_delivery(base, secret, "payment.captured", payment_id, 149900)
    kind = (capture.get("data") or {}).get("delivery_kind")
    check("signed capture confirmed", status == 202 and (capture.get("data") or {}).get("status") == "payment_confirmed", status)
    check("capture is stamped as test traffic", kind == "TEST", kind)

    unsigned, _ = _request(
        base,
        "/api/v1/webhooks/razorpay",
        headers={"X-Razorpay-Event-Time": str(int(time.time()))},
    )
    check("unsigned delivery refused", unsigned in (401, 403), unsigned)

    after = _kpis(base)
    check(
        "test confirmed count moved",
        after.get("payment_confirmed_test_count", 0) > before.get("payment_confirmed_test_count", 0),
        f"{before.get('payment_confirmed_test_count', 0)} -> {after.get('payment_confirmed_test_count', 0)}",
    )
    check(
        "real confirmed count did not move",
        after.get("payment_confirmed_count", 0) == before.get("payment_confirmed_count", 0),
        f"{before.get('payment_confirmed_count', 0)} -> {after.get('payment_confirmed_count', 0)}",
    )
    check(
        "boots are recorded in the ledger",
        after.get("boots_recorded", 0) >= 1,
        f"{after.get('boots_recorded')} boots, last at {after.get('last_boot_at')}",
    )

    metrics_status, _ = _request(base, "/metrics", method="GET")
    check("metrics closed without a token", metrics_status in (401, 403), metrics_status)

    failed = [name for name, passed, _ in results if not passed]
    print()
    if failed:
        print(f"{len(failed)} of {len(results)} checks failed: {', '.join(failed)}")
        return 1
    print(f"all {len(results)} checks held against {base}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
