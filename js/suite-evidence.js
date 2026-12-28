/* Fills the suite-evidence page from /api/v1/suite/size.
   External file, not inline: the deployment's CSP allows script-src 'self'
   only, so an inline script on a served page never runs. */
(function () {
  var headline = document.getElementById("headline");
  var sub = document.getElementById("sub");
  function set(id, value) { var el = document.getElementById(id); if (el) el.textContent = value; }
  fetch("https://omnirevive-os.onrender.com/api/v1/suite/size", { cache: "no-store" })
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(function (body) {
      var d = (body && body.data) || {};
      var run = d.last_run || null;
      if (run) {
        headline.textContent = run.passed.toLocaleString("en-IN") + " passed";
        sub.textContent = d.tests.toLocaleString("en-IN") + " collected, " + run.skipped
          + " skipped, " + run.failed + " failed in the last full run";
        set("run", run.passed + " passed, " + run.skipped + " skipped, " + run.failed + " failed of " + run.total);
        set("commit", run.commit || "not recorded");
        set("ran-at", run.ran_at || "not recorded");
        set("method", run.method || "not recorded");
      } else {
        headline.textContent = (d.tests || 0).toLocaleString("en-IN") + " collected";
        sub.textContent = "No run of the suite is recorded for this build.";
      }
      set("collected", d.tests != null ? d.tests.toLocaleString("en-IN") : "not collected");
      set("command", d.command || "not recorded");
    })
    .catch(function () {
      headline.textContent = "the record could not be read";
      sub.textContent = "This page reads /api/v1/suite/size; the request failed. The artifact it serves is frontend/data/suite-size.json.";
      headline.className = "big err";
    });
})();
