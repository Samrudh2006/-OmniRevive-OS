# Connect a test payment and see what happens

A stranger can go from nothing to a signed payment event moving a counter, in
about five minutes, without anyone editing a server. This page is the whole
path, with the commands that were actually run.

Service: `https://omnirevive-os.onrender.com`

## 1. Register

```bash
curl -s -X POST https://omnirevive-os.onrender.com/api/v1/merchants/register \
  -H 'Content-Type: application/json' \
  -d '{"name":"Your Business","email":"you@yourbusiness.example"}'
```

You get back:

```json
{
  "merchant_id": "merch_bf058ccc87e24a44",
  "is_test_merchant": true,
  "api_key": "omk_...",
  "webhook_secret": "whsec_...",
  "webhook_url": "https://omnirevive-os.onrender.com/api/v1/webhooks/razorpay",
  "show_key_once": true
}
```

The API key is shown once and stored only as a hash. The webhook secret is what
signs your deliveries; keep it. Your merchant starts as a **test merchant**, so
nothing it sends can be read as a real recovery.

## 2a. Point Razorpay's test webhooks at it

In the Razorpay test dashboard: Settings, Webhooks, Add a webhook.

- URL: the `webhook_url` above
- Secret: the `webhook_secret` you were issued
- Active events: `payment.failed` and `payment.captured`

Razorpay signs each delivery with HMAC-SHA256 over the request body using that
secret. The service recomputes it with your stored secret and refuses anything
that does not match, so a delivery signed with a different merchant's secret
cannot land in your ledger.

## 2b. Or send a signed delivery yourself

No Razorpay account needed. This is exactly what Razorpay would send:

```bash
SECRET='whsec_...your secret...'
BODY='{"event":"payment.failed","id":"evt_1","payload":{"payment":{"entity":{"id":"pay_test_001","amount":149900,"currency":"INR","status":"failed","error_code":"GATEWAY_TIMEOUT"}}}}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $2}')

curl -s -X POST https://omnirevive-os.onrender.com/api/v1/webhooks/razorpay \
  -H 'Content-Type: application/json' \
  -H "X-Razorpay-Signature: $SIG" \
  -H "X-Razorpay-Event-Time: $(date +%s)" \
  -d "$BODY"
```

An accepted delivery answers `202`. The same request without the signature
header answers `401`; with another merchant's signature it answers `403`.

Then a capture, which is the only thing that confirms a recovery:

```bash
BODY='{"event":"payment.captured","id":"evt_2","payload":{"payment":{"entity":{"id":"pay_test_001","amount":149900,"currency":"INR","status":"captured"}}}}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $2}')
curl -s -X POST https://omnirevive-os.onrender.com/api/v1/webhooks/razorpay \
  -H 'Content-Type: application/json' \
  -H "X-Razorpay-Signature: $SIG" \
  -H "X-Razorpay-Event-Time: $(date +%s)" \
  -d "$BODY"
```

The response carries `delivery_kind: "TEST"` for a test merchant.

## 3. Watch it

```bash
curl -s https://omnirevive-os.onrender.com/api/v1/dashboard/summary \
  | jq '.data.kpis | {net_recovery_rate, recovery_initiated_count, payment_confirmed_count,
                      payment_confirmed_test_count, payment_confirmed_test_recovered_gmv,
                      unmatched_captures, measurement_window}'
```

A test merchant's events move `payment_confirmed_test_count`, never
`payment_confirmed_count`. The page shows both, with the words: a test delivery
is not a recovery.

## 3b. Read your own counts, not the deployment's

The dashboard reports the whole deployment, which includes everyone else's
traffic. Your own numbers are here:

```bash
curl -s https://omnirevive-os.onrender.com/api/v1/merchants/me/summary \
  -H "X-API-Key: $YOUR_API_KEY" | jq
```

You get `recovery_initiated_count`, `payment_confirmed_count`,
`payment_confirmed_recovered_gmv_inr`, `confirmed_recovery_rate_pct` and
`test_traffic` for your merchant only, plus `counted_since`, the earliest ledger
row it counted from. The rate is `null` until something was initiated, because a
capture with nothing behind it is not a rate.

## 4. Becoming a real merchant

Only an operator holding the deployment's CFO credential can promote a merchant
out of test mode, so nobody can walk into the real numbers:

```bash
curl -s -X POST https://omnirevive-os.onrender.com/api/v1/merchants/merch_xxx/activate \
  -H "X-API-Key: $CFO_KEY"
```

After that, deliveries signed with that merchant's secret are stamped
`delivery_kind: "REAL"` and they move the real counters.

## What was measured, 28 December 2026

Run against the live deployment:

- registration returned a merchant id, an `omk_` key, a `whsec_` secret and the webhook URL
- a `payment.captured` delivery signed with that merchant's own secret answered `202` with `status: payment_confirmed` and `delivery_kind: TEST`
- the same delivery unsigned answered `401`
- a delivery signed with another merchant's secret answered `403`
- the dashboard reported the confirmed test count and the real count separately

## What this does not do yet

- **No money moves.** No gateway API key is configured on this deployment, so a
  scheduled retry records `NO_GATEWAY_CREDENTIALS` rather than creating a
  payment link. Captures are counted; links are not issued.
- **Storage is not guaranteed across a deploy.** The database is on the
  container disk, not a persistent mount. Both outcomes have been observed:
  four deploys today started empty and one booted with a row that survived.
- **The outbound half is unbuilt.** Until `RAZORPAY_KEY_ID` and
  `RAZORPAY_KEY_SECRET` are set, the service can receive and count, but it
  cannot ask a gateway to take the money.
