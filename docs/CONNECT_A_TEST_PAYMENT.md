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

These are Razorpay's own steps, from their documentation (read 28 December 2026,
[Accounts and Settings, Webhooks](https://razorpay.com/docs/payments/dashboard/account-settings/webhooks)):

1. Log in to the Razorpay Dashboard and switch to **Test mode**.
2. Go to **Accounts & Settings**, then click **Webhooks** under *Website and app
   settings*.
3. Click **+ Add New Webhook**.
4. In the Webhook Setup pop-up:
   - **URL**: the `webhook_url` from step 1 above. It must be https; Razorpay
     will not accept a localhost address.
   - **Secret**: paste the `webhook_secret` you were issued. Razorpay uses it to
     sign every delivery; the service recomputes the signature with the same
     secret and refuses anything that does not match. (Razorpay's docs note the
     webhook secret is separate from your API key secret.)
   - **Alert Email**: your address, so a failing endpoint tells you.
   - **Active Events**: tick `payment.failed` and `payment.captured`. Those are
     the two this service acts on.
5. Click **Create Webhook**.

Test mode keeps a separate webhook URL from live mode, so you can run this
without touching live traffic.

To make Razorpay send a delivery, make a payment in Test mode: their docs say
test events are triggered by a transaction done in Test mode, and the payload
shape is the same as live. There is no dashboard "webhook simulator" button;
what their docs describe is a test-mode transaction, a staging endpoint, or a
third-party interceptor. If you reach for an interceptor, note that Razorpay
blacklists the common ones as webhook URLs, including `webhook.site`,
`requestbin.com`, `beeceptor.com`, `ngrok.io` and `localhost`, so paste your own
staging or deployed URL, which is what this page gives you. Each delivery
carries an `x-razorpay-event-id`, which is how a duplicate is distinguished from
a repeat.

Verified against Razorpay's own docs on 28 December 2026:
<https://razorpay.com/docs/payments/dashboard/account-settings/webhooks> and the
"Test Webhooks" page linked from it.

### What Razorpay sends, and how it is verified

- The signature is HMAC-SHA256 with your webhook secret as the key and the **raw
  request body** as the message, in the `X-Razorpay-Signature` header.
- The service compares it in constant time against the secret stored for that
  merchant, before any other merchant secret. A delivery signed with another
  merchant's secret is refused with `403`.
- The body is not parsed before it is verified. Razorpay's docs warn about this
  and the service follows it: the signature is checked against the bytes as they
  arrived.
- A delivery with no signature at all is refused with `401`.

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

An accepted delivery answers `202`. The same request without a signature header
answers `401`, and so does a signature computed with another merchant's secret:
both are refused as unauthenticated, which is the code to expect when you are
debugging a mismatch.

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
row it counted from, as epoch seconds rather than a formatted time. The rate is `null` until something was initiated, because a
capture with nothing behind it is not a rate.

## 3c. Watch the recovery it queued

A failed payment is not only recorded. The pipeline diagnoses it, picks a retry
time, and writes the retry to a durable queue with the time it is due. You can
read that queue with your own key:

```bash
curl -s "https://omnirevive-os.onrender.com/api/v1/merchants/me/retries" \
  -H "X-API-Key: omk_..." | python3 -m json.tool
```

Each row carries the payment id, the amount, the attempt number, the status
(`PENDING`, `CLAIMED`, `EXECUTED`, `FAILED`, `CANCELLED`), the time it is due in
IST, and the delivery kind, so a test retry is labelled as test traffic. Your
summary also carries `pending_retries`, so a queued recovery is visible before
it runs.

When the due time arrives, the worker executes the retry through the gateway and
writes the outcome to the same ledger you read with
`/api/v1/merchants/me/deliveries`: `retry.executed` when the gateway accepted it,
`retry.failed` with the reason when it did not.

One honest limit: with no gateway credentials configured, the retry executes
against the adapter that has no credential and is recorded as `retry.failed`
with that reason. That is deliberate. A recovery that did not happen is never
counted as one, so a merchant without live keys sees the loop run and see the
reason it could not move money, rather than a confirmed recovery it did not get.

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

Walked end to end against the live deployment as a stranger would, following
only the commands on this page, at 17:43 IST:

```
merchant merch_0b57d4d78f784710  is_test True  show_key_once True
url https://omnirevive-os.onrender.com/api/v1/webhooks/razorpay
signed payment.failed  -> 202 accepted_for_recovery
signed payment.captured -> payment_confirmed, delivery_kind TEST
summary: net_recovery_rate "unavailable (no recoveries initiated yet)"
         real initiated 0 | real confirmed 0 | test confirmed 1 | unmatched_captures 0
own summary: real 0/0, rate None, test {'recoveries_initiated': 1, 'confirmed': 1}
own retries: rty_fb0ea83cfd44 pay_test_001 PENDING TEST due 28 Dec 2026, 06:28:38 PM IST
own deliveries: payment.failed SCHEDULE_MANDATE_RETRY TEST, payment.captured RECORD_PAYMENT_CONFIRMED TEST
ledger with the key: view "merchant", 2 rows, both TEST
unsigned delivery 401 | signature from another merchant's secret 401
```

Reading that back: registration handed out an https URL, the signed failure was
accepted and the signed capture confirmed, both were stamped TEST, the real
counters stayed at zero, the rate stayed absent because nothing real was
initiated, the retry was queued with its due time in IST, and both rows appear in
the merchant's own delivery list with the time each was recorded.

Walking it found two defects in this page rather than in the service, both fixed
the same day: it told a reader to use a Razorpay "webhook simulator", which their
current docs do not describe (they trigger test events with a Test-mode
transaction and blacklist the common interceptor hosts), and it said a signature
from another merchant's secret answers 403 when the deployment answers 401. Both
are corrected above. An earlier walk the same day found two defects in the
service, also fixed: the failure path was not stamped TEST, and registration
handed out an `http://` URL because the app sees http behind the proxy.

## Reading the ledger without a key

The public console reads the ledger with no key, so it is served the **sandbox
view**: rows the ledger stamped `TEST`, plus the deployment's own boot records.
Nothing belonging to a real merchant appears in it, and that holds without
anyone editing the code, because a real merchant's rows are not test rows.

With your key you get your own rows and nothing else:

```bash
curl -s "https://omnirevive-os.onrender.com/api/v1/audit/events?limit=20" \
  -H "X-API-Key: $YOUR_API_KEY" | jq '.data | {view, total_returned}'
```

`view` reads `sandbox` for an anonymous caller and `merchant` for a keyed one.
The promise-to-pay list, the dispatch list and the evaluation traces carry no
merchant field at all, so only an operator key reads them, and the page says so
where those tables would be.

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
