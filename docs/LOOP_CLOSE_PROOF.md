# The recovery loop, closed on the live host

Two payment failures were sent to `https://omnirevive-os.onrender.com` on
28 December 2026, each signed with the webhook secret the service issued at
registration. The service scheduled a retry for each, and the worker claimed and
executed both retries. The rows below are the ledger's own record, read from
`GET /api/v1/audit/events` on the deployment before the next deploy wiped the
instance disk.

All three are **test traffic**. No payment gateway key is configured on this
deployment, so no money moved and no real recovery happened. The gateway refusal
is recorded by the service itself, in the row.

## Row 1: pay_pagewalk_001

| field | value |
| --- | --- |
| merchant | merch_5f93a110e75c4b3b |
| failure recorded | 28 Dec 2026, 13:04:56 IST, `payment.failed`, action `SCHEDULE_MANDATE_RETRY`, `decision.delivery_kind` TEST |
| retry scheduled | rty_b3d63cb8b2ac, due 45 minutes after the failure |
| retry executed | 28 Dec 2026, 13:49:58 IST, sequence 4, `retry.failed`, action `EXECUTE_SCHEDULED_RETRY` |
| delivery kind | TEST |
| gateway result | `success: false`, `status: NO_GATEWAY_CREDENTIALS` |
| reason, verbatim | "RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are not configured on this deployment" |

## Row 2: pay_barwalk_133707

| field | value |
| --- | --- |
| merchant | merch_b6e2a1cf74a94ed5 |
| failure recorded | 28 Dec 2026, 13:37:07 IST, `payment.failed`, action `SCHEDULE_MANDATE_RETRY`, `decision.delivery_kind` TEST |
| retry scheduled | rty_f87e84a89d32, due 14:22:07 IST |
| retry executed | 28 Dec 2026, 14:22:08 IST, sequence 5, `retry.failed`, action `EXECUTE_SCHEDULED_RETRY` |
| delivery kind | TEST |
| gateway result | `success: false`, `status: NO_GATEWAY_CREDENTIALS` |
| reason, verbatim | "RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are not configured on this deployment" |
| worker log, same second | "Retry rty_f87e84a89d32 for pay_barwalk_133707: NO_GATEWAY_CREDENTIALS (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are not configured on this deployment)" |

## Row 3: pay_loop2_151326, on the build that serves the sandbox view

Queued after the 4613437 deploy, so this one runs on the same build the public
page now uses.

| field | value |
| --- | --- |
| merchant | merch_406e1f5a83ca4086 (test) |
| failure recorded | 28 Dec 2026, 15:13:27 IST, sequence 2, `payment.failed`, action `SCHEDULE_MANDATE_RETRY`, `decision.delivery_kind` TEST |
| retry scheduled | rty_25bad665ebad, due 15:58:27 IST |
| retry executed | 28 Dec 2026, 15:58:31 IST, sequence 3, `retry.failed`, action `EXECUTE_SCHEDULED_RETRY` |
| delivery kind | TEST |
| gateway result | `success: false`, `status: NO_GATEWAY_CREDENTIALS` |
| reason, verbatim | "RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are not configured on this deployment" |
| merchant's own retry row | status FAILED, `last_error` the same sentence |
| merchant summary after | recovery_initiated_count 0, payment_confirmed_count 0, confirmed_recovery_rate_pct null, pending_retries 0, test_traffic {recoveries_initiated 1, confirmed 0} |

The anonymous log view does not show this line, because it names a payment id:
that is the filter working, not a missing log.

## What this does and does not prove

It proves the pipeline runs end to end on the deployed host: a signed failure is
accepted, classified, scheduled, claimed by the worker at its due time, executed,
and the outcome written to the tamper-evident ledger with the traffic kind on it.

It does not prove a recovery. With no gateway credential the attempt cannot move
money, and the service says so in its own words. The honest statement of the
week-one bar is therefore: a working URL, a working loop, and a real number that
reads zero because nothing has been recovered yet, with the reason recorded
rather than hidden.

## Why the read had to happen before the push

The ledger and the retry queue live on the instance's own disk. Every deploy
starts a new process with an empty database, so a queued retry and its outcome
disappear with the deploy that follows. Both rows above were read back before
the next push. `GET /api/v1/audit/verify` now says where the chain begins and
that it cannot vouch for records before the current process started, because
reporting a truncated history as a plain success is worse than no check at all.
