// Load test for OmniRevive OS. Open source (k6 is AGPL-3.0), runs locally or in CI.
//
//   k6 run -e BASE_URL=https://omnirevive-os.antideploy.com monitoring/k6/load-test.js
//
// The scenario reads the endpoints a visitor and the console actually call, and
// the thresholds fail the run when the app misses them.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8773';

// One load generator is one IP, and the app rate-limits per client. Send a
// distinct forwarded-for per VU so the run measures the app, not the limiter
// merging ten simulated visitors into one bucket. Set SPOOF=false to measure
// the limiter's single-client ceiling instead.
const SPOOF = (__ENV.SPOOF || 'true') !== 'false';
const CLIENT_HEADERS = SPOOF
  ? { 'X-Forwarded-For': `198.51.100.${(__VU % 250) + 1}` }
  : {};

const readFailures = new Rate('omnirevive_read_failures');
const turnLatency = new Trend('omnirevive_voice_turn_ms', true);

export const options = {
  scenarios: {
    steady: {
      executor: 'constant-vus',
      vus: Number(__ENV.VUS || 10),
      duration: __ENV.DURATION || '30s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1500'],
    omnirevive_read_failures: ['rate<0.01'],
  },
};

export default function () {
  const headers = CLIENT_HEADERS;

  const landing = http.get(`${BASE}/`, { headers });
  check(landing, { 'landing 200': (r) => r.status === 200 }) || readFailures.add(1);

  const health = http.get(`${BASE}/health`, { headers });
  check(health, { 'health 200': (r) => r.status === 200 }) || readFailures.add(1);

  const summary = http.get(`${BASE}/api/v1/dashboard/summary`, { headers });
  check(summary, { 'summary 200': (r) => r.status === 200 }) || readFailures.add(1);

  const metrics = http.get(`${BASE}/metrics`, { headers });
  check(metrics, { 'metrics 200': (r) => r.status === 200 && r.body.includes('omnirevive_') }) || readFailures.add(1);

  // A real turn against the sandbox invoice, which is the path a visitor takes.
  const turn = http.post(
    `${BASE}/api/v1/b2b/voice/turn`,
    JSON.stringify({
      call_session_id: `call_k6_${__VU}_${__ITER}`,
      invoice_id: 'inv_enterprise_998',
      customer_speech_text: 'Naa payment fail ayyindi, enti chestaru?',
      invoice_amount: 42500,
      preferred_voice: 'en-IN-NeerjaExpressiveNeural',
    }),
    { headers: { ...headers, 'Content-Type': 'application/json' } },
  );
  turnLatency.add(turn.timings.duration);
  check(turn, {
    'turn 200': (r) => r.status === 200,
    'turn has speech': (r) => {
      try { return Boolean(r.json('data.agent_speech_response')); } catch (e) { return false; }
    },
  }) || readFailures.add(1);

  sleep(1);
}
