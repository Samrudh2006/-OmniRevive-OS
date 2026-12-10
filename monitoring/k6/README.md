# Load test

k6 is open source (AGPL-3.0) and runs on the same box as the app, so this needs
no hosted service.

    # local
    k6 run -e BASE_URL=http://127.0.0.1:8773 monitoring/k6/load-test.js

    # the live site
    k6 run -e BASE_URL=https://omnirevive-os.antideploy.com monitoring/k6/load-test.js

The scenario exercises the five requests a visitor and the console actually
make: the landing page, `/health`, `/api/v1/dashboard/summary`, `/metrics`, and
a real sandbox voice turn on `inv_enterprise_998`. Thresholds fail the run when
error rate passes 1% or p95 passes 1500 ms.

## Measured on 10 Dec 2026, local build, 10 VUs, 20 s

| run | requests | http_req_failed | p95 latency | voice turn p95 | checks |
| --- | --- | --- | --- | --- | --- |
| distinct clients per VU (`SPOOF=true`, default) | 950 | 0.00% | 30.1 ms | 85.4 ms | 100% |
| one shared client (`SPOOF=false`) | 460 | 13.91% | 51.0 ms | - | 78.98% |

The failing requests in the shared-client run are `429`s from the rate limiter
(`backend/app/middleware/rate_limiter.py`: 120 requests/min general, 40/min on
sensitive routes, per client, 60 s sliding window). That is the limiter doing
its job, not a defect: ten simulated visitors on one address really do exceed a
per-client budget.

`SPOOF=true` sends a distinct `X-Forwarded-For` per VU so a run measures the app
rather than the limiter merging every VU into one bucket. It only works because
the limiter trusts forwarded addresses from a proxy peer (loopback, private
ranges, and Cloudflare's published ranges); a direct client sending its own
`X-Forwarded-For` is still keyed by its socket address.

## Per-connection ceiling

The limiter also keeps a coarse bucket per socket address (`PEER_RPM_MULTIPLIER`,
default 4x the per-client limit) so rotating `X-Forwarded-For` cannot buy
unlimited requests. On the real app, 130 requests from one address with a
distinct `X-Forwarded-For` on each, run with `PEER_RPM_MULTIPLIER=1`: 120
answered, the remaining 10 got `429`. Behind Cloudflare the ceiling stays off,
because the edge supplies `CF-Connecting-IP` (a single value a client cannot
rotate) and one edge address legitimately carries many visitors.
