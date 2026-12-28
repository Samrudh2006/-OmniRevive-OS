# What is real, what is simulated, and how to check

This document is for someone who has never seen the project and wants to know,
in ten minutes, what this service actually does, which parts are measured, which
parts are generated, and how to verify each claim themselves. Every claim below
has a command next to it. If a command does not produce the stated result, the
claim is false and the document is wrong.

Written 28 December 2026 IST against `https://omnirevive-os.onrender.com`.

## What the service is

A payment-failure recovery control plane. A payment gateway reports a failed
payment. The service diagnoses the failure, applies policy, asks a policy engine
(AWS Cedar) whether it may act, then either schedules a retry, creates a payment
link, or escalates to a human. Every decision is written to a hash-chained audit
ledger. A background worker executes scheduled retries when their due time
arrives and records what the gateway said.

## Check the live deployment in one command

```bash
python scripts/verify_live.py https://omnirevive-os.onrender.com
```

It walks the product's own claims against the running service: health, the rate
label, registration issuing credentials, a signed failure accepted, a signed
capture confirmed and stamped as test traffic, an unsigned delivery refused, the
test counters moving while the real ones do not, boots recorded in the ledger,
and `/metrics` closed without a token. Exit 0 means every check held. Nothing it
does spends money or promotes a merchant to live traffic.

## The one number that matters

A recovery is **confirmed** only when a signed `payment.captured` webhook
arrives from the gateway for a payment the service tried to recover. The
recovery rate is `confirmed / initiated`. Nothing else moves it: not a decision,
not a scheduled retry, not an executed retry, not a heuristic rail answering.

Current value on the live deployment: **0 confirmed of 0 initiated**, because no
merchant traffic has arrived and no gateway credential exists.

```bash
curl -s https://omnirevive-os.onrender.com/api/v1/dashboard/summary \
  | jq '.data.kpis | {net_recovery_rate, recovery_initiated_count, payment_confirmed_count}'
```

Reproduce the whole counting path locally, including the moment the rate moves:

```bash
python -m pytest tests/test_recovery_counting_end_to_end.py -v
```

Ten signed failure webhooks go through the real pipeline; the worker runs ahead
of the retry delay so every row is due; all ten reach the gateway; the rate stays
`0.00%` over a denominator of ten. Then four signed `payment.captured` webhooks
arrive, and the rate moves to exactly `40.00%` with ₹4,000.00 confirmed and the
denominator unchanged. A duplicate delivery is answered `ignored_duplicate` and
changes nothing.

## What is real

| Thing | How to check |
| --- | --- |
| Ingestion with HMAC verification, replay window, per-merchant secrets | `python -m pytest tests/test_stage3_financial_safety.py tests/test_adversarial.py -v` |
| Idempotency (one capture counted once) | the duplicate test in `tests/test_recovery_counting_end_to_end.py` |
| Policy gates (quiet hours, discount clamp, high-value escalation) and Cedar decisions | `python -m pytest tests/test_cedar_execution_and_multitenancy.py tests/test_aws_cedar_bedrock.py -v` |
| Hash-chained audit ledger with tamper detection | `python -m pytest tests/test_audit_hash_chain.py tests/test_audit_tampering_deep.py -v` |
| Durable retry queue: SQLite table, atomic claim, worker, outcome in the ledger | `python -m pytest tests/test_retry_scheduler.py tests/test_recovery_counting_end_to_end.py -v` |
| Tenant isolation on the audit read paths | `python -m pytest tests/test_tenant_isolation.py -v` |
| Metrics for the queue and the recovery counts | `python -m pytest tests/test_metrics_real_numbers.py -v` |
| The worker runs in production | `curl -s https://omnirevive-os.onrender.com/api/v1/logs/recent \| jq -r '.data.logs[] \| select(.module=="RetryScheduler") \| .message'` |

The last one prints `Retry worker started, polling every 5s` on every instance
boot. If it is absent, the worker is not running on that instance.

## What is simulated

**The 77.00% figure.** It is a generated cohort of 100 synthetic failure cases
run through the real decision code. No merchant traffic is involved. The site
labels it "SIMULATION · GENERATED COHORT" and prints the real counters beside it.
You can see the same distinction in the API:

```bash
curl -s https://omnirevive-os.onrender.com/api/v1/benchmark/latest \
  | jq '.data | {run_count, is_simulated, benchmark_cohort, recovery_rate_pct, total_transactions}'
```

`is_simulated: true` and `benchmark_cohort` naming the generated cohort are the
fields to read before quoting the rate.

**The rails other than Razorpay.** Every gateway result now carries `rail`,
`rail_kind` and `moves_money`. `rail_kind: "HEURISTIC"` with `moves_money: false`
means that rail computed an answer and moved no money. The neobank rail
(`GROWW_JUPITER_FI`, `SALARY_CYCLE_HEURISTIC_AUTOPAY`) is one of these: it mints a
mandate id and an "optimized" salary-cycle time and calls no provider.

```bash
python -m pytest tests/test_rail_honesty.py -v
```

**The failure classification.** Diagnosis is a deterministic error-code catalog
plus a cosine-similarity heuristic, not a model score. The log line says so:
`Diagnosed pay_x as INSUFFICIENT_FUNDS (heuristic cosine similarity 0.27 to the
INSUFFICIENT_FUNDS prototype; not calibrated)`.

**The streamed transaction feed.** There is none on the page. The console used
to open an SSE stream of generated merchant failures into an "orchestration
terminal" element, and a caption was added to it on 28 December saying the feed
was simulated. The element does not exist in any page this repository serves, so
neither the feed nor the caption ever rendered. The dead stream was removed the
same day; if a live feed comes back it will be because a user asked for one, and
it will carry that caption.

**The retry delay model.** A Weibull hazard function over preset parameters
chooses the delay. The default is 45 minutes. It is not fitted to observed data
because there is no observed data yet.

## The retry queue, and where it stops

A `DELAYED_RETRY` decision writes a row to `scheduled_retries` in the same SQLite
database as the ledger. A worker started with the app claims due rows with one
conditional `UPDATE` (two workers cannot double-fire), calls the gateway, and
writes `retry.executed` or `retry.failed` into the ledger with the rail that ran.

What survives what, measured on the live deployment:

- A worker crash: the row stays `CLAIMED` and is released back to `PENDING`. It
  fires again.
- A process restart on the same disk: the row survives.
- **A deploy: the row is lost.** The deployment stores SQLite on the container
  filesystem (`/api/v1/health/ready` reports `persistence: local_only`), and a
  deploy replaces that filesystem. A queued retry with a 45-minute delay dies if
  a deploy happens inside those 45 minutes. This was measured on 27 December
  2026: row `rty_da35a0b45ebb` was queued at 23:15 with a due time of 00:00:36,
  the instance restarted at 23:51, and the row and the whole ledger were gone.

The fix is a persistent disk or an external database. It is a Render service
configuration change and is not done.

### Two observations, 27-28 December 2026

1. Row `rty_da35a0b45ebb` was queued at 23:15 with a due time of 00:00:36. The
   instance was replaced by a deploy at 23:51. The row was gone, and so was the
   whole ledger: the new instance answered `0` events.
2. A second row, `rty_02c11899047c`, was queued at 00:07:09 and executed by the
   worker at 00:52:12 on the same instance, with no restart in between. The
   ledger block reads `retry.failed`, `rail: RazorpayTestAdapter`,
   `rail_kind: REAL_GATEWAY_UNCONFIGURED`, `moves_money: true`, `configured:
   false`, reason `NO_GATEWAY_CREDENTIALS`. A push at 00:54 redeployed the
   service, and the dashboard went back to `unavailable (0 confirmed)` with 0
   initiated.

The second row is the queue working. The wipe after it is the disk. Both are
visible in the deployment's own log buffer at `/api/v1/logs/recent`.

### Correction, 28 December 2026

The sentence above says a deploy discards the ledger. That is too strong. Of
five deploys observed that day, four started with an empty ledger and one booted
with a row that had survived, so storage on this deployment is not reliable in
either direction. What can be stated is the weaker, true thing: the database is
on the container disk rather than a persistent mount, so its contents are not
guaranteed across a deploy, and the page now says exactly that instead of
promising a wipe. The mechanism is not known from inside the service.

Because of this, the dashboard no longer presents a bare zero. The KPI payload
carries `measurement_window` with `counted_since`, `durable_across_deploy` and a
sentence saying the numbers are counted since the process started and, on an
ephemeral disk, that a deploy discards them. A zero that means "the disk was
replaced" is not a measurement of no traffic, and the page now says which one it
is.

## What you need to make the number real

| Credential | What it unlocks | Where it goes |
| --- | --- | --- |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` (test keys, `rzp_test_...`) | A retry that reaches Razorpay and creates a real payment link instead of returning `NO_GATEWAY_CREDENTIALS` | Render environment variables; the adapter builds its client at process start, so a restart is enough and no code change is needed |
| `RAZORPAY_WEBHOOK_SECRET` | Verified `payment.captured` webhooks, which are the only thing that moves the confirmed rate | Render environment variables, plus a public webhook URL pointed at `/api/v1/webhooks/razorpay` |
| `METRICS_TOKEN` | Reading `/metrics` on the deployment | Render environment variables. With it unset the deployment answers `403` by design rather than publishing the exposition |

Until the first two exist, the honest state of the recovery rate is zero, and the
service says so rather than inventing traffic.

## Running it locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DATABASE_PATH=/tmp/omnirevive
export OMNIREVIVE_SKIP_BOOT_BENCHMARK=1     # skip the boot cohort run
export OMNIREVIVE_SKIP_RETRY_WORKER=1       # skip the background poller when you want a still process
uvicorn backend.app.main:app --port 8000
```

The full suite: `python -m pytest tests/ -q` (1003 tests). Two voice-synthesis
tests need the bundled eSpeak NG library (`espeakng-loader`, in
`requirements.txt`); where it is not installed they skip with a message naming
it, and CI asserts it is present so they cannot skip there silently.

### Verified from a clean clone, 28 December 2026

These are the exact steps above, run in a fresh clone with a fresh virtualenv,
with the results observed:

```bash
git clone https://github.com/Samrudh2006/-OmniRevive-OS.git && cd -- -OmniRevive-OS
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_PATH=/tmp/omnirevive OMNIREVIVE_SKIP_BOOT_BENCHMARK=1 OMNIREVIVE_SKIP_RETRY_WORKER=1
uvicorn backend.app.main:app --port 8000
```

- `pip install -r requirements.txt` completed in 16 seconds.
- `GET /health` answered `200` with `{"status": "healthy", "version": "1.2.0"}`.
- `GET /metrics` answered `200` with 51 `omnirevive_*` series, including the
  zero-valued confirmed-recovery and retry samples.
- `GET /api/v1/dashboard/summary` answered with `net_recovery_rate
  "unavailable (0 confirmed)"`, 0 initiated, 0 confirmed.
- The two voice-synthesis tests pass in that environment, which confirms they
  skip only for the missing library and not for any other reason.

Reading the metrics locally, where no token is configured, `/metrics` is open.
On a deployment it is closed unless `METRICS_TOKEN` is set:

```bash
curl -s http://localhost:8000/metrics | grep -E 'omnirevive_(payment_confirmed|scheduled_retries|recovery_)'
```

The counts are published as zero even before anything happens, so `0` and
"missing" are different answers.

## Known gaps, in the open

1. No persistent disk, so a deploy discards the ledger and any queued retry.
2. No Razorpay test key on the deployment, so every retry records
   `NO_GATEWAY_CREDENTIALS` and the rate stays at zero by construction.
3. `METRICS_TOKEN` is unset on the deployment, so `/metrics` answers `403`.
4. Five real businesses are not onboarded; there is no merchant traffic.
5. The rail router can still choose a heuristic rail for a decision; it is now
   labelled as one everywhere it is recorded, and it never counts as a recovery.

## The certificate bundle, pinned

Every outbound HTTPS request this service makes verifies against the CA bundle
in `certifi`. Until 28 December 2026 the bundle was not pinned: `requirements.txt`
listed `httpx` with a range and left `certifi` to whatever pip resolved at build
time, and the version that resolved here (2026.07.22) carried the
`emSign ECC Root CA - G3` root.

That root is GHSA-6q48-6c7w-9gw2 / CVE-2026-144304, severity critical. Eight
eMudhra intermediates chaining to it were revoked on 18 October 2026 for
`cACompromise`. An attacker holding one of those keys can issue a certificate
that any hostname verifies against, and this deployment trusts that root on the
outbound path it uses for gateway calls and webhook deliveries. It was the one
advisory of the twenty-eight on the repository that was both installed and
reachable from running code.

`requirements.txt` now pins `certifi==2026.11.20`. 2026.10.18 removed every
emSign root; 2026.10.19 restored the ones not affected and keeps G3 out; the
pin sits above both.

What the pin was checked against, on 28 December 2026:

| check | result |
| --- | --- |
| bundle version in the venv after installing the pin | `2026.11.20` |
| `emSign ECC Root CA - G3` present in `cacert.pem` | no (it was present in 2026.07.22) |
| TLS handshake to `httpbin.org` with `verify=certifi.where()` | `TLSv1.3`, `TLS_AES_256_GCM_SHA384` |
| peer certificate issuer | Let's Encrypt `YE2`, valid to 3 Feb 2027 |
| webhook-shaped POST (a `payment.failed` delivery, `delivery_kind: TEST`) | HTTP 200, payload echoed back |

`tests/test_certifi_bundle_is_pinned.py` fails if the pin is removed or lowered
below 2026.10.19, and fails if the resolved bundle still carries the G3 root.

The PyJWT advisory on the same list was left alone on purpose: it is installed
only because `redis` declares it, and no code in this repository imports it, so
there is no call path to fix.
