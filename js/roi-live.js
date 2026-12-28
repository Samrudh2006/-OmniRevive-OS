/* Benchmark-backed figures for the UI.
 *
 * Two endpoints own these numbers:
 *   GET /api/v1/benchmark/latest   the newest POST /api/v1/benchmark/run result
 *   GET /api/v1/analytics/roi      the projection built from that run's rate
 *
 * Nothing here invents a recovery rate. With no benchmark run in this
 * deployment the rate is null, every derived figure is null, and the UI shows
 * "not run" instead of a number.
 */
(function () {
  var state = {
    loaded: false,
    runCount: 0,
    rate: null,
    txRate: null,
    total: null,
    atRisk: null,
    recovered: null,
    cost: null,
    escalations: null,
    safetySuppressions: null,
    quietHourDeferrals: null,
    latency: null,
    breakdown: null,
    measuredAt: null,
    cohortGenerated: true
  };
  var waiters = [];

  function notify() {
    var fns = waiters.slice();
    waiters.length = 0;
    fns.forEach(function (fn) { try { fn(state); } catch (e) {} });
  }

  function num(v) { return (typeof v === "number" && isFinite(v)) ? v : null; }

  var api = {
    state: state,
    available: function () { return state.rate !== null; },
    onReady: function (fn) {
      if (state.loaded) { try { fn(state); } catch (e) {} } else { waiters.push(fn); }
    },

    /* Newest benchmark run, from the deployment's own cache. */
    refresh: function () {
      return fetch("https://omnirevive-os.onrender.com/api/v1/benchmark/latest", { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          var d = (j && j.data) ? j.data : null;
          var runs = d ? Number(d.run_count || 0) : 0;
          state.runCount = runs;
          state.cohortGenerated = d ? d.is_simulated !== false : true;
          if (d && runs > 0 && num(d.gmv_recovery_rate_pct) !== null) {
            state.rate = d.gmv_recovery_rate_pct;
            state.txRate = num(d.recovery_rate_pct);
            state.total = num(d.total_transactions);
            state.atRisk = num(d.at_risk_gmv);
            state.recovered = num(d.recovered_gmv);
            state.cost = num(d.false_positive_cost_inr);
            state.escalations = num(d.human_escalations);
            state.safetySuppressions = num(d.safety_suppressions);
            state.quietHourDeferrals = num(d.quiet_hour_deferrals);
            state.latency = num(d.mean_latency_ms);
            state.breakdown = (d.breakdown && typeof d.breakdown === "object") ? d.breakdown : null;
            state.measuredAt = d.measured_at || null;
          } else {
            state.rate = null; state.txRate = null; state.total = null; state.atRisk = null;
            state.recovered = null; state.cost = null; state.escalations = null;
            state.safetySuppressions = null; state.quietHourDeferrals = null;
            state.latency = null; state.breakdown = null; state.measuredAt = null;
          }
          state.loaded = true;
          notify();
          return state;
        })
        .catch(function () {
          state.loaded = true;
          state.rate = null;
          notify();
          return state;
        });
    },

    /* Server-side projection for the sliders. */
    roi: function (params) {
      var q = new URLSearchParams({
        monthly_gmv: String(params.monthly_gmv),
        failure_rate_pct: String(params.failure_rate_pct)
      });
      if (params.avg_ticket_size) q.set("avg_ticket_size", String(params.avg_ticket_size));
      return fetch("https://omnirevive-os.onrender.com/api/v1/analytics/roi?" + q.toString(), { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { return (j && j.data) ? j.data : null; })
        .catch(function () { return null; });
    },

    fmtInr: function (n) {
      if (num(n) === null) return "n/a";
      return "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 0 });
    },
    fmtCompact: function (n) {
      if (num(n) === null) return "n/a";
      var v = Number(n);
      if (Math.abs(v) >= 10000000) return "₹" + (v / 10000000).toFixed(1) + " Cr";
      if (Math.abs(v) >= 100000) return "₹" + (v / 100000).toFixed(1) + " L";
      return "₹" + v.toLocaleString("en-IN", { maximumFractionDigits: 0 });
    },
    fmtCount: function (n) {
      if (num(n) === null) return "n/a";
      return Number(n).toLocaleString("en-IN");
    },
    notRun: "Not run yet",
    /* One line for the architecture deep-dive: measured, or an honest empty state. */
    metricsLine: function () {
      if (state.rate === null) return "No benchmark run in this deployment";
      var parts = [];
      if (state.txRate != null) parts.push(state.txRate.toFixed(1) + "% tx recovery");
      parts.push(state.rate.toFixed(2) + "% GMV recovery");
      if (state.recovered != null) parts.push("₹" + Math.round(state.recovered).toLocaleString("en-IN") + " recovered");
      return "Simulated on run " + state.runCount + ": " + parts.join(" · ");
    },
    note: function () {
      return state.rate !== null
        ? "Simulated on the newest run (" + state.runCount + "); the cohort is generated by the runner, not real merchant traffic"
        : "No benchmark run in this deployment, so there is no recovery rate to project";
    }
  };

  /* ---- landing estimator (Monthly GMV / failure rate sliders) ---- */
  function paintEstimator(data) {
    var rate = data ? data.benchmark_recovery_rate_pct : null;
    var recEl = document.getElementById("roi-recovered-display");
    var accEl = document.getElementById("roi-accounts-display");
    var recNote = document.getElementById("roi-recovered-note");
    var accNote = document.getElementById("roi-accounts-note");
    var footNote = document.getElementById("roi-foot-note");
    if (typeof rate !== "number") {
      if (recEl) recEl.textContent = "Not run yet";
      if (accEl) accEl.textContent = "Not run yet";
      if (recNote) recNote.textContent = "No benchmark run in this deployment, so no rate to project";
      if (accNote) accNote.textContent = "Needs the same measured rate";
      if (footNote) footNote.textContent = "Run the benchmark to get a measured rate";
      return;
    }
    if (recEl) recEl.textContent = api.fmtCompact(data.projected_annual_recovered_gmv_inr);
    if (accEl) accEl.textContent = api.fmtCount(data.retained_customers_monthly);
    if (recNote) recNote.textContent = "Simulated " + Number(rate).toFixed(2) + "% GMV recovery on a generated cohort";
    if (accNote) accNote.textContent = "Recovered transactions per month at that rate";
    if (footNote) footNote.textContent = "Cohort generated by the benchmark runner, not real merchant traffic";
  }

  var estimatorTimer = null;
  api.updateEstimator = function () {
    var g = document.getElementById("roi-gmv-slider");
    var f = document.getElementById("roi-failure-slider");
    if (!g || !f) return;
    var gmvCr = parseFloat(g.value) || 10;
    var failPct = parseFloat(f.value) || 12;
    var gd = document.getElementById("roi-gmv-display");
    if (gd) gd.textContent = "₹" + gmvCr + " Cr";
    var fd = document.getElementById("roi-failure-display");
    if (fd) fd.textContent = failPct + "%";
    clearTimeout(estimatorTimer);
    estimatorTimer = setTimeout(function () {
      api.roi({ monthly_gmv: gmvCr * 10000000, failure_rate_pct: failPct, avg_ticket_size: 2500 }).then(paintEstimator);
    }, 150);
  };

  /* ---- dashboard ROI panel (Monthly GMV / failure rate sliders) ---- */
  function paintLive(data) {
    var rate = data ? data.benchmark_recovery_rate_pct : null;
    var outMonthly = document.getElementById("roi-out-monthly");
    var outAnnual = document.getElementById("roi-out-annual");
    var outUsers = document.getElementById("roi-out-users");
    var rateNote = document.getElementById("roi-out-rate-note");
    var growthNote = document.getElementById("roi-out-growth-note");
    if (typeof rate !== "number") {
      if (outMonthly) outMonthly.textContent = "Not run yet";
      if (outAnnual) outAnnual.textContent = "Not run yet";
      if (outUsers) outUsers.textContent = "Not run yet";
      if (rateNote) rateNote.textContent = "No benchmark run in this deployment";
      if (growthNote) growthNote.textContent = "Needs the same measured rate";
      return;
    }
    if (outMonthly) outMonthly.textContent = api.fmtInr(data.projected_monthly_recovered_gmv_inr);
    if (outAnnual) outAnnual.textContent = api.fmtInr(data.projected_annual_recovered_gmv_inr);
    if (outUsers) outUsers.textContent = api.fmtCount(data.retained_customers_monthly) + " / mo";
    if (rateNote) rateNote.textContent = "Simulated " + Number(rate).toFixed(2) + "% GMV recovery on a generated cohort";
    if (growthNote) growthNote.textContent = "Same measured rate, x12";
  }

  var liveTimer = null;
  api.updateLiveCalculator = function () {
    var g = document.getElementById("slider-gmv");
    var f = document.getElementById("slider-fail");
    if (!g || !f) return;
    var gmv = parseFloat(g.value) || 10000000;
    var failRate = parseFloat(f.value) || 12.5;
    var gLabel = document.getElementById("slider-gmv-val");
    if (gLabel) {
      gLabel.textContent = gmv >= 10000000
        ? "₹" + (gmv / 10000000).toFixed(2) + " Cr"
        : "₹" + (gmv / 100000).toFixed(0) + " Lakhs";
    }
    var fLabel = document.getElementById("slider-fail-val");
    if (fLabel) fLabel.textContent = failRate.toFixed(1) + "%";
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () {
      api.roi({ monthly_gmv: gmv, failure_rate_pct: failRate, avg_ticket_size: 2500 }).then(paintLive);
    }, 150);
  };

  /* The hero's numbers are this deployment's own counters: measured, not typed
     in, and zero until a merchant's signed webhooks arrive. */
  function loadRealTraffic() {
    var ev = document.getElementById("hero-real-events");
    var ini = document.getElementById("hero-real-initiated");
    var conf = document.getElementById("hero-real-confirmed");
    var gmv = document.getElementById("hero-real-gmv");
    var confBig = document.getElementById("hero-real-confirmed-big");
    var iniBig = document.getElementById("hero-real-initiated-big");
    var lat = document.getElementById("hero-real-latency");
    var latN = document.getElementById("hero-real-latency-n");
    if (!ev && !ini && !conf && !gmv) return;
    fetch("https://omnirevive-os.onrender.com/api/v1/dashboard/summary", { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        var k = (j && j.data && j.data.kpis) || null;
        if (!k) return;
        if (ev) ev.textContent = k.recovery_initiated_count != null ? k.recovery_initiated_count : "0";
        if (ini) ini.textContent = k.recovery_initiated_count != null ? k.recovery_initiated_count : "0";
        if (conf) conf.textContent = k.payment_confirmed_count != null ? k.payment_confirmed_count : "0";
        if (gmv) gmv.textContent = k.payment_confirmed_recovered_gmv || "₹0.00";
        if (confBig) confBig.textContent = k.payment_confirmed_count != null ? k.payment_confirmed_count : "0";
        if (iniBig) iniBig.textContent = k.recovery_initiated_count != null ? k.recovery_initiated_count : "0";
        if (lat) lat.textContent = (k.mean_latency_ms !== null && k.mean_latency_ms !== undefined) ? Number(k.mean_latency_ms).toFixed(2) + " ms" : "n/a";
        if (latN) latN.textContent = k.latency_samples != null ? k.latency_samples : "0";
        var testLine = document.getElementById("hero-test-line");
        if (testLine) {
          var t = k.payment_confirmed_test_count || 0;
          testLine.textContent = t > 0
            ? t + " more confirmed from a test delivery made with a merchant's own signing secret. A test delivery is not a recovery and is counted apart."
            : "";
        }
        /* A zero that is really "the disk was replaced" has to say so, or it
           reads as a measurement of no traffic. */
        var win = document.getElementById("hero-real-window");
        var w = (j && j.data && j.data.kpis && j.data.kpis.measurement_window) || null;
        if (win && w && w.note) win.textContent = w.note;
      })
      .catch(function () { /* leave the zeros in place; they are the honest default */ });
  }

  function bind() {
    var pairs = [["roi-gmv-slider", "roi-failure-slider", api.updateEstimator],
                 ["slider-gmv", "slider-fail", api.updateLiveCalculator]];
    pairs.forEach(function (pair) {
      [pair[0], pair[1]].forEach(function (id) {
        var el = document.getElementById(id);
        if (el && !el.__omniRoiBound) {
          el.__omniRoiBound = true;
          el.addEventListener("input", pair[2]);
          el.addEventListener("change", pair[2]);
        }
      });
    });
    // render once with whatever the deployment has
    if (document.getElementById("roi-gmv-slider")) api.updateEstimator();
    if (document.getElementById("slider-gmv")) api.updateLiveCalculator();
    loadRealTraffic();
  }

  /* The header FX ticker publishes a rate only when a feed supplies one. */
  function loadFxTicker() {
    var el = document.getElementById("os-fx-usdinr");
    if (!el) return;
    fetch("https://omnirevive-os.onrender.com/api/v1/gateways/fx-rates", { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        var usd = j && j.data && j.data.USD ? j.data.USD : null;
        if (usd && usd.quote_available && typeof usd.spot_rate_inr === "number") {
          el.textContent = "₹" + usd.spot_rate_inr.toFixed(2);
          el.title = "reference rate";
        } else {
          el.textContent = "n/a";
          el.title = "no FX feed is connected";
        }
      })
      .catch(function () { el.textContent = "n/a"; el.title = "no FX feed is connected"; });
  }

  /* Fill the page's [data-benchmark] fields (hero cards, summary panel) from the
     same cache, through the service that owns that mapping. */
  function loadBenchmarkFields() {
    var path = location.protocol === "file:" ? "./services/benchmarkService.js" : "/-OmniRevive-OS/services/benchmarkService.js";
    import(path)
      .then(function (m) { if (m && m.loadLatestBenchmark) return m.loadLatestBenchmark(); })
      .catch(function () {});
  }

  window.OmniRoi = api;
  if (!window.updateLandingRoiCalculator) window.updateLandingRoiCalculator = function () { api.updateEstimator(); };
  if (!window.updateLiveRoiCalculator) window.updateLiveRoiCalculator = function () { api.updateLiveCalculator(); };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", loadFxTicker);
  } else {
    loadFxTicker();
  }
  loadBenchmarkFields();
  api.refresh().then(function () {
    if (document.getElementById("roi-gmv-slider")) api.updateEstimator();
    if (document.getElementById("slider-gmv")) api.updateLiveCalculator();
  });
})();
