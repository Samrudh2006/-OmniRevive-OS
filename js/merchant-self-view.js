/* A merchant's own counts, on the page, from its API key.
   The key is used for this request only: it is read from the field, sent in the
   X-API-Key header, and never stored. A separate file because the page's
   Content-Security-Policy allows only same-origin scripts. */
(function () {
  function el(id) { return document.getElementById(id); }

  function line(label, value) {
    return '<div class="flex justify-between gap-4 py-1 border-b border-slate-200/60 dark:border-slate-700/60">' +
      '<span class="text-slate-500 dark:text-slate-400">' + label + '</span>' +
      '<span class="font-bold text-slate-800 dark:text-slate-100">' + value + '</span></div>';
  }

  function render(data) {
    var box = el("merchant-key-result");
    if (!box) return;
    var rate = data.confirmed_recovery_rate_pct;
    box.innerHTML =
      line("Merchant", data.merchant_id) +
      line("Ledger rows", data.ledger_rows) +
      line("Recoveries initiated", data.recovery_initiated_count) +
      line("Confirmed by the gateway", data.payment_confirmed_count) +
      line("Confirmed recovered", "₹" + Number(data.payment_confirmed_recovered_gmv_inr || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })) +
      line("Confirmed recovery rate", rate === null || rate === undefined ? "not available: nothing initiated yet" : rate + "%") +
      line("Test traffic", (data.test_traffic && data.test_traffic.confirmed ? data.test_traffic.confirmed : 0) + " confirmed, counted apart") +
      line("Recoveries queued", data.pending_retries === null || data.pending_retries === undefined ? "not available" : data.pending_retries);
    box.hidden = false;
  }

  function renderDeliveries(rows) {
    var box = el("merchant-key-deliveries");
    if (!box) return;
    if (!rows || !rows.length) {
      box.innerHTML = '<div class="text-slate-500 dark:text-slate-400">No deliveries yet. Send one and it appears here with the time it was recorded.</div>';
      box.hidden = false;
      return;
    }
    var html = '<div class="font-bold text-slate-700 dark:text-slate-200 pb-1">Recent deliveries</div>' +
      '<div class="overflow-x-auto"><table class="w-full text-left"><thead><tr class="text-slate-500 dark:text-slate-400">' +
      '<th class="py-1 pr-3 font-medium">Recorded</th><th class="py-1 pr-3 font-medium">Event</th>' +
      '<th class="py-1 pr-3 font-medium">Payment</th><th class="py-1 pr-3 font-medium">Action</th>' +
      '<th class="py-1 font-medium">Traffic</th></tr></thead><tbody>';
    rows.forEach(function (r) {
      html += '<tr class="border-t border-slate-200/60 dark:border-slate-700/60">' +
        '<td class="py-1 pr-3">' + (r.recorded_at || "") + '</td>' +
        '<td class="py-1 pr-3 font-mono">' + (r.event_type || "") + '</td>' +
        '<td class="py-1 pr-3 font-mono">' + (r.payment_id || "") + '</td>' +
        '<td class="py-1 pr-3 font-mono">' + (r.action_taken || "") + '</td>' +
        '<td class="py-1">' + (r.delivery_kind || "-") + '</td></tr>';
    });
    box.innerHTML = html + '</tbody></table></div>';
    box.hidden = false;
  }

  function renderRetries(data) {
    var box = el("merchant-key-retries");
    if (!box) return;
    var rows = data && data.retries ? data.retries : [];
    if (!rows.length) {
      box.innerHTML = '<div class="text-slate-500 dark:text-slate-400">Nothing queued. A failed payment queues one recovery with the time it is due; it appears here before it runs.</div>';
      box.hidden = false;
      return;
    }
    var html = '<div class="font-bold text-slate-700 dark:text-slate-200 pb-1">Queued and executed recoveries</div>' +
      '<div class="overflow-x-auto"><table class="w-full text-left"><thead><tr class="text-slate-500 dark:text-slate-400">' +
      '<th class="py-1 pr-3 font-medium">Due</th><th class="py-1 pr-3 font-medium">Payment</th>' +
      '<th class="py-1 pr-3 font-medium">Amount</th><th class="py-1 pr-3 font-medium">Status</th>' +
      '<th class="py-1 pr-3 font-medium">Traffic</th><th class="py-1 font-medium">Outcome</th></tr></thead><tbody>';
    rows.forEach(function (r) {
      var outcome = r.status === "EXECUTED" ? "gateway accepted it"
        : r.status === "FAILED" ? (r.last_error || "did not execute")
        : r.status === "CANCELLED" ? "cancelled"
        : "waiting for its time";
      html += '<tr class="border-t border-slate-200/60 dark:border-slate-700/60">' +
        '<td class="py-1 pr-3">' + (r.due_at || "") + '</td>' +
        '<td class="py-1 pr-3 font-mono">' + (r.payment_id || "") + '</td>' +
        '<td class="py-1 pr-3">\u20b9' + Number(r.amount_inr || 0).toLocaleString("en-IN") + '</td>' +
        '<td class="py-1 pr-3 font-mono">' + (r.status || "") + '</td>' +
        '<td class="py-1 pr-3">' + (r.delivery_kind || "-") + '</td>' +
        '<td class="py-1">' + (outcome) + '</td></tr>';
    });
    box.innerHTML = html + '</tbody></table></div>';
    box.hidden = false;
  }

  function fail(message) {
    var box = el("merchant-key-result");
    if (!box) return;
    box.textContent = message;
    box.hidden = false;
  }

  function check() {
    var input = el("merchant-key-input");
    var key = input && input.value ? input.value.trim() : "";
    if (!key) { fail("Paste the API key you were issued at registration."); return; }
    fetch("https://omnirevive-os.onrender.com/api/v1/merchants/me/summary", { headers: { "Accept": "application/json", "X-API-Key": key } })
      .then(function (r) {
        if (r.status === 401 || r.status === 403) throw new Error("That key was not accepted. A merchant key is required, not an operator key.");
        if (!r.ok) throw new Error("The service answered " + r.status + ".");
        return r.json();
      })
      .then(function (j) { if (j && j.data) render(j.data); else fail("No data came back."); })
      .catch(function (e) { fail(e.message); });

    fetch("https://omnirevive-os.onrender.com/api/v1/merchants/me/deliveries?limit=10", { headers: { "Accept": "application/json", "X-API-Key": key } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && j.data) renderDeliveries(j.data.deliveries); })
      .catch(function () { /* the counts above already tell the story */ });

    fetch("https://omnirevive-os.onrender.com/api/v1/merchants/me/retries?limit=10", { headers: { "Accept": "application/json", "X-API-Key": key } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j && j.data) renderRetries(j.data); })
      .catch(function () { /* the counts above already tell the story */ });
  }

  var button = el("merchant-key-check");
  if (button) button.addEventListener("click", check);
})();
