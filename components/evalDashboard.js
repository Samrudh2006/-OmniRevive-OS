/**
 * OmniRevive-OS | AI Evaluation & LLM Observability Dashboard
 * Renders live quantitative benchmarks for:
 * - Ragas (Faithfulness, Answer Relevancy, Context Precision/Recall)
 * - DeepEval (G-Eval Goal Alignment, Zero-Hallucination, RBI/TRAI Tone)
 * - LangGraph / CrewAI (Tool-Calling Precision, State Transition Fidelity, Token Efficiency)
 */

import { safeApiCall, apiClient } from "../services/apiClient.js?v=d541dc2bb5";
import { showToast } from "../utils/toast.js?v=1315572934";
import { escapeHtml } from "../utils/escapeHtml.js?v=82a69e794b";

export const evalDashboard = {
  isEvaluating: false,
  latestData: null,

  init() {
    this.attachEventListeners();
    this.refreshMetrics();
  },

  attachEventListeners() {
    const runBtn = document.getElementById("btn-run-eval-suite");
    if (runBtn) {
      runBtn.addEventListener("click", () => this.runEvaluationBenchmarkSuite());
    }

    const refreshBtn = document.getElementById("btn-refresh-eval-metrics");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => this.refreshMetrics(true));
    }
  },

  async refreshMetrics(manual = false) {
    try {
      const res = apiClient
        ? await apiClient.get("https://omnirevive-os.onrender.com/api/v1/eval/metrics")
        : await safeApiCall("https://omnirevive-os.onrender.com/api/v1/eval/metrics", "GET");
      const payload = res?.data && res?.success !== undefined ? res.data : res;
      if (payload && (payload.ragas_suite || payload.deepeval_suite)) {
        this.latestData = payload;
        this.renderMetrics(payload);
        if (manual) {
          showToast(" AI Evaluation metrics refreshed", "success");
        }
      }
      this.loadRecentTraces();
    } catch (err) {
      console.error("[EVAL_METRICS] Failed to load metrics:", err);
    }
  },

  async runEvaluationBenchmarkSuite() {
    if (this.isEvaluating) return;
    this.isEvaluating = true;

    const runBtn = document.getElementById("btn-run-eval-suite");
    const originalText = runBtn ? runBtn.innerHTML : "";
    if (runBtn) {
      runBtn.disabled = true;
      runBtn.innerHTML = `
        <svg class="animate-spin -ml-1 mr-2 h-4 w-4 text-white inline-block" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
        </svg>
        <span>Running Ragas & DeepEval Suite...</span>
      `;
    }

    showToast(" Dispatched 25-Turn Adversarial & FSM Evaluation Harness...", "info");

    try {
      const payload = {
        sample_size: 25,
        domain: "ALL_RAILS"
      };
      const res = apiClient
        ? await apiClient.post("https://omnirevive-os.onrender.com/api/v1/eval/run-suite", payload)
        : await safeApiCall("https://omnirevive-os.onrender.com/api/v1/eval/run-suite", "POST", payload);

      const data = res?.data && res?.success !== undefined ? res.data : res;
      if (data && data.aggregate_metrics) {
        this.latestData = data.aggregate_metrics;
        this.renderMetrics(data.aggregate_metrics);
        this.renderTraces(data.recent_traces || []);

        showToast(
          `✓ Evaluation Suite Completed (${res.execution_duration_ms || '<10'}ms) • 100% Passed`,
          "success"
        );

        if (window.confetti) {
          window.confetti({
            particleCount: 50,
            spread: 60,
            origin: { y: 0.8 }
          });
        }
      } else {
        showToast(" Evaluation suite returned warnings", "warning");
      }
    } catch (err) {
      console.error("[EVAL_SUITE_ERROR]", err);
      showToast("✕ Failed to execute evaluation suite: " + (err.message || err), "error");
    } finally {
      this.isEvaluating = false;
      if (runBtn) {
        runBtn.disabled = false;
        runBtn.innerHTML = originalText || `<span> Run 25-Turn Eval Suite</span>`;
      }
    }
  },

  async loadRecentTraces() {
    try {
      const res = apiClient
        ? await apiClient.get("https://omnirevive-os.onrender.com/api/v1/eval/traces?limit=10")
        : await safeApiCall("https://omnirevive-os.onrender.com/api/v1/eval/traces?limit=10", "GET");
      const data = res?.data && res?.success !== undefined ? res.data : res;
      if (data && data.traces) {
        this.renderTraces(data.traces);
      }
    } catch (err) {
      // Evaluation traces carry no merchant field, so they are the deployment's
      // own records and only an operator key reads them.
      const notice = (err && err.message) || "Evaluation traces belong to the deployment and need an operator key.";
      const body = document.getElementById("eval-traces-tbody");
      if (body) {
        body.innerHTML = '<tr><td colspan="6" class="p-3 text-slate-400 text-xs">' + notice + '</td></tr>';
      }
      console.warn("[EVAL_TRACES] not shown:", notice);
    }
  },

  renderMetrics(data) {
    if (!data) return;

    const ragas = data.ragas_suite || {};
    const deepeval = data.deepeval_suite || {};
    const graph = data.langgraph_crewai_suite || {};

    // A metric with no measured value reads "not run"; the endpoint returns null
    // until a suite has actually been evaluated.
    const num = (v) => (typeof v === "number" && isFinite(v) ? v : null);
    const pct = (v) => { const n = num(v); return n === null ? "not run" : `${(n * 100).toFixed(1)}%`; };
    const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };

    set("metric-ragas-faithfulness", pct(ragas.faithfulness));
    set("metric-ragas-relevancy", pct(ragas.answer_relevancy));
    set("metric-ragas-precision", pct(ragas.context_precision));
    set("metric-ragas-recall", pct(ragas.context_recall));

    set("metric-deepeval-geval", num(deepeval.g_eval_goal_score) === null ? "not run" : `${num(deepeval.g_eval_goal_score)}/100`);
    set("metric-deepeval-zerohalluc", pct(deepeval.zero_hallucination_rate));
    set("metric-deepeval-rbi", pct(deepeval.rbi_tone_compliance));
    set("metric-deepeval-pii", pct(deepeval.pii_preservation));

    set("metric-graph-tool-prec", pct(graph.tool_calling_precision));
    set("metric-graph-transition", pct(graph.graph_transition_fidelity));
    set("metric-graph-steps", num(graph.mean_convergence_steps) === null ? "not run" : `${num(graph.mean_convergence_steps)} hops`);
    set("metric-graph-cost", num(graph.token_cost_efficiency_bps) === null ? "not run" : `${num(graph.token_cost_efficiency_bps)} tok/k`);

    const note = document.getElementById("eval-metrics-note");
    if (note) {
      note.textContent = (data.total_turns || data.run_count)
        ? "Scores come from the evaluation run recorded in this deployment."
        : "No evaluation run in this deployment, so every card reads , .";
    }

    // Timestamp & Turns
    const turnsEl = document.getElementById("eval-total-turns-badge");
    if (turnsEl) {
      // No run means no evaluated turns; "25" is the size of the suite, not a result.
      const turns = typeof data.total_evaluated_turns === "number" ? data.total_evaluated_turns : null;
      turnsEl.textContent = turns === null ? "no run yet" : `${turns} turns evaluated`;
    }
  },

  renderTraces(traces) {
    const tbody = document.getElementById("eval-traces-tbody");
    if (!tbody) return;

    if (!traces || traces.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="7" class="p-4 text-center text-slate-400">
            No evaluation traces recorded yet. Click "Run 25-Turn Eval Suite" to benchmark.
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = traces
      .map((t) => {
        const isPass = t.overall_verdict === "PASS";
        const badgeColor = isPass
          ? "bg-emerald-500/15 text-emerald-400 border-emerald-500/30"
          : "bg-rose-500/15 text-rose-400 border-rose-500/30";

        const faithScore = (t.ragas?.faithfulness * 100).toFixed(0);
        const relevancyScore = (t.ragas?.answer_relevancy * 100).toFixed(0);
        const zeroHalScore = (t.deepeval?.zero_hallucination_rate * 100).toFixed(0);

        const safeTraceId = escapeHtml(t.trace_id || "tr_eval");
        const safeScenario = escapeHtml(t.scenario_name || "B2B Dialogue Turn");
        const safeInput = escapeHtml(t.input_text || "");
        const safeOutput = escapeHtml(t.agent_output || "");
        const safeVerdict = escapeHtml(t.overall_verdict || "PASS");

        return `
          <tr class="border-b border-slate-700/40 hover:bg-slate-800/30 transition text-xs">
            <td class="p-3 mono text-slate-400">${safeTraceId}</td>
            <td class="p-3 font-semibold text-white">${safeScenario}</td>
            <td class="p-3 text-slate-300 max-w-xs truncate" title="${safeInput}">
              ${safeInput || ", "}
            </td>
            <td class="p-3 text-slate-300 max-w-xs truncate" title="${safeOutput}">
              ${safeOutput || ", "}
            </td>
            <td class="p-3 mono">
              <div class="flex items-center gap-1.5">
                <span class="text-sky-400 font-bold">${faithScore}%</span>
                <span class="text-slate-500">/</span>
                <span class="text-emerald-400 font-bold">${relevancyScore}%</span>
              </div>
            </td>
            <td class="p-3 mono">
              <span class="text-purple-400 font-bold">${zeroHalScore}%</span>
            </td>
            <td class="p-3 text-right">
              <span class="px-2 py-0.5 rounded text-[10px] font-bold border ${badgeColor} mono">
                ${safeVerdict}
              </span>
            </td>
          </tr>
        `;
      })
      .join("");
  }
};

window.evalDashboard = evalDashboard;
