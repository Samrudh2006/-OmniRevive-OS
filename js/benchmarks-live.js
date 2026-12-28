/* The four live figures on the cohort report: this deployment's own counters.
   A separate file because the page's Content-Security-Policy allows only
   scripts from this origin, so an inline block would never run. */
(function () {
  function set(id, value) {
    var el = document.getElementById(id);
    if (el && value !== undefined && value !== null) el.textContent = value;
  }
  fetch("https://omnirevive-os.onrender.com/api/v1/dashboard/summary", { headers: { "Accept": "application/json" } })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (j) {
      var k = (j && j.data && j.data.kpis) || null;
      if (!k) return;
      set("live-ingested", k.recovery_initiated_count);
      set("live-initiated", k.recovery_initiated_count);
      set("live-confirmed", k.payment_confirmed_count);
      set("live-gmv", k.payment_confirmed_recovered_gmv);
      var w = k.measurement_window || null;
      if (w && w.note) set("live-window", w.note);
    })
    .catch(function () { /* leave n/a: an unread number is not a zero */ });
})();
