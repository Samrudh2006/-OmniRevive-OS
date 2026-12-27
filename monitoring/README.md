# Monitoring (open source, self-hosted)

Prometheus, Grafana OSS and Uptime Kuma, all free software running on your own
machine or server. Nothing here needs a paid plan or an account with a vendor.

```
monitoring/
  docker-compose.yml                 Prometheus + Grafana + Uptime Kuma
  prometheus/prometheus.yml          scrapes the app's own /metrics endpoint
  grafana/dashboards/omnirevive-os.json
  grafana/provisioning/              datasource + dashboard auto-load
  uptime-kuma/monitors.json          monitor definitions to add in the UI
```

## Run it

```bash
cd monitoring
export GRAFANA_ADMIN_PASSWORD='choose-one'
export APP_METRICS_TARGET='omnirevive-os.onrender.com'   # host only, no scheme
docker compose up -d
```

Grafana on http://localhost:3000, Prometheus on http://localhost:9090,
Uptime Kuma on http://localhost:3001. The dashboard loads itself into the
OmniRevive folder.

## What the dashboard plots

Every panel reads a metric the app exports today at `/metrics`, not a number
typed into a file:

| Panel | Metric |
| --- | --- |
| Request rate by route | `omnirevive_http_requests_total` |
| Diagnostic latency p95 | `omnirevive_diagnostic_latency_seconds_bucket` |
| HTTP request duration p95 | `omnirevive_http_request_duration_seconds_bucket` |
| Idempotency collisions blocked | `omnirevive_idempotency_collisions_total` |
| Recovery GMV by stage | `omnirevive_recovery_initiated_gmv_inr_total`, `omnirevive_payment_confirmed_recovered_gmv_inr_total`, `omnirevive_settlement_confirmed_gmv_inr_total` |

The three GMV series are separate ledger stages and are not additive; the panel
keeps them apart on purpose.

`tests/test_monitoring_artifacts.py` fails if a dashboard query names a metric
the app does not export, so the dashboard cannot drift away from the code.

## Uptime Kuma

Add the monitors from `monitors.json` in the Uptime Kuma UI. One of them is
inverted on purpose: the CFO approval queue must answer 401 to an anonymous
caller, so 401 is the healthy status there and a 200 is the alert.

`/metrics` stays closed with 403 until `METRICS_TOKEN` is set on the host; until then, Prometheus has no deployment scrape data.

## Alerts

`prometheus/rules.yml` holds four rules over metrics the app really exports: the
scrape target is down, more than 2% of requests are 5xx for 10 minutes,
diagnostic p95 above 500 ms, and a rate-limit storm. `alertmanager` renders its
config at container start and sends them to one address, his Gmail by default:

```bash
export ALERT_EMAIL='samrudhdwivedula12@gmail.com'   # default if unset
export SMTP_FROM='you@gmail.com'
export SMTP_SMARTHOST='smtp.gmail.com:587'
export SMTP_USERNAME='you@gmail.com'
export SMTP_PASSWORD='app-password-from-google'
```

Until those SMTP values are set, Alertmanager starts but cannot deliver mail;
the alerts still fire in its UI on http://localhost:9093. Gmail needs an app
password, not the account password, and the repo never stores it.

## Not running yet

Grafana, Prometheus, Alertmanager and Uptime Kuma are configured here and not
deployed anywhere. Nothing in this repo hosts them, so today they collect
nothing: the dashboard, the rules and the monitors start working the moment the
stack is up on a host and `APP_METRICS_TARGET` points at the live site. Say it
that way rather than claiming monitoring is live.

## Lighthouse

`lighthouse/lighthouserc.json` holds the score targets (performance 90,
accessibility 95, best practices 95, SEO 95, LCP under 2.5 s, CLS under 0.1) and
runs three passes against the live URL on the mobile preset. Lighthouse CI is
MIT-licensed and runs locally:

```bash
npx @lhci/cli@0.14.x autorun --config=monitoring/lighthouse/lighthouserc.json
```

`lighthouse/baseline-2026-12-10.json` is the full report from the first run
against https://razorrevive-os.onrender.com/ on 10 Dec 2026 (that host is now retired; the
live site is https://omnirevive-os.onrender.com/), kept so the next
run has something to be compared against. The numbers from that run:

| Run (10 Dec 2026, mobile) | Performance | Accessibility | Best practices | SEO | LCP | CLS | TTFB |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cold start | 53 | 100 | 96 | 100 | 4.6 s | 0 | 9,060 ms |
| Warm | 58 | 100 | 96 | 100 | 4.7 s | 0 | 320 ms |

Accessibility, SEO and best practices already clear their targets on the live
build. Performance does not: LCP is roughly twice the 2.5 s budget, and the
first request after an idle period spends about nine seconds waiting for the
host. That is the thing to fix, and it is measured, not guessed.
