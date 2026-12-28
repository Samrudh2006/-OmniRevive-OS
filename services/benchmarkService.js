import { safeApiCall, showToast } from "./apiClient.js?v=d541dc2bb5";
import { escapeHtml } from "../utils/escapeHtml.js?v=82a69e794b";

const labels = {
  TRANSIENT_GATEWAY: "Gateway outage",
  INSUFFICIENT_FUNDS: "Insufficient funds",
  EXPIRED_MANDATE: "Expired mandate",
  ABANDONED_AUTH: "Abandoned authentication",
  SUSPICIOUS_VELOCITY: "Suspicious velocity",
};
const colors = ["#2563eb", "#8b5cf6", "#f97316", "#06b6d4", "#ef4444"];
const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const stamp = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
let pendingRun;
let latest;

function display(field, value) {
  document.querySelectorAll(`[data-benchmark="${field}"]`).forEach(el => { el.textContent = value; });
}
function percent(n) { return `${n.toFixed(2)}%`; }
function empty() {
  // No run in this deployment: every benchmark field stays empty rather than
  // keeping whatever placeholder the page shipped with. The hero card says so in
  // words instead of showing an em dash where a number belongs.
  document.querySelectorAll("[data-benchmark]").forEach(el => { el.textContent = ", "; });
  document.querySelectorAll('[data-benchmark="status"]').forEach(el => { el.textContent = "No benchmark run in this deployment yet."; });
  document.querySelectorAll("[data-benchmark-hero]").forEach(el => { el.hidden = true; });
  document.querySelectorAll('[data-benchmark-empty="hero"]').forEach(el => { el.hidden = false; });
}
function render(s) {
  if (!s?.run_count) { empty(); return; }
  document.querySelectorAll("[data-benchmark-hero]").forEach(el => { el.hidden = false; });
  document.querySelectorAll('[data-benchmark-empty="hero"]').forEach(el => { el.hidden = true; });
  const values = {
    status: `Measured at ${stamp.format(new Date(s.measured_at * 1000))} IST · ${s.run_count} ${s.run_count === 1 ? "run" : "runs"} · ${s.total_transactions} cases in latest run`,
    total: s.total_transactions,
    atRisk: inr.format(s.at_risk_gmv),
    recovered: inr.format(s.recovered_gmv),
    yield: percent(s.gmv_recovery_rate_pct),
    txRate: percent(s.recovery_rate_pct),
    cost: inr.format(s.false_positive_cost_inr),
    human: s.human_escalations,
    suppression: s.safety_suppressions,
    deferrals: s.quiet_hour_deferrals,
    accuracy: percent(s.classification_accuracy_pct),
    latency: `${s.mean_latency_ms.toFixed(2)} ms`,
  };
  for (const [field, value] of Object.entries(values)) display(field, value);
  const rows = Object.entries(s.breakdown);
  const names = rows.map(([id]) => labels[id] ?? id);
  document.querySelectorAll("[data-benchmark-breakdown]").forEach(table => {
    table.innerHTML = rows.map(([, stat], i) => `<tr>
      <td class="p-3 font-semibold">${escapeHtml(names[i])}</td><td class="p-3">${stat.total}</td>
      <td class="p-3">${inr.format(stat.gmv_at_risk)}</td><td class="p-3">${stat.recovered}</td>
      <td class="p-3">${inr.format(stat.gmv_recovered)}</td>
      <td class="p-3">${stat.total ? percent(stat.recovered / stat.total * 100) : ", "}</td>
    </tr>`).join("");
  });
  document.querySelectorAll("[data-benchmark-legend]").forEach(el => {
    el.textContent = names.map((label, i) => `${label}: ${rows[i][1].total}`).join(" · ");
  });
  document.querySelectorAll("[data-benchmark-donut]").forEach(svg => {
    svg.replaceChildren();
    let offset = 0;
    const circumference = 2 * Math.PI * 14;
    rows.forEach(([, stat], i) => {
      const segment = circumference * stat.total / s.total_transactions;
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      for (const [key, value] of Object.entries({cx: 18, cy: 18, r: 14, fill: "none", stroke: colors[i % colors.length],
        "stroke-width": 5, "stroke-dasharray": `${segment} ${circumference - segment}`, "stroke-dashoffset": -offset})) {
        circle.setAttribute(key, value);
      }
      svg.append(circle);
      offset += segment;
    });
  });
}

export async function loadLatestBenchmark() {
  if (pendingRun) return pendingRun;
  if (latest) return render(latest);
  try {
    latest = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/benchmark/latest");
    render(latest);
  } catch {
    display("status", "Benchmark results unavailable. You can run the benchmark again.");
  }
}

export async function runBenchmarkAction() {
  if (pendingRun) return pendingRun;
  display("status", "Running diagnostic benchmark…");
  pendingRun = (async () => {
    try {
      const data = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/benchmark/run", "POST");
      latest = data.summary;
      render(latest);
      showToast("Diagnostic benchmark completed", "success");
    } catch (err) {
      render(latest);
      showToast(err.message, "error");
      if (!latest?.run_count) display("status", "Benchmark did not complete.");
    } finally {
      pendingRun = undefined;
    }
  })();
  return pendingRun;
}
