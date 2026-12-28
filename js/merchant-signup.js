/* Register a merchant from the page, with no terminal.
   One request issues a merchant id, an API key, a webhook secret and the URL a
   gateway should call. The key is shown here and handed to the counts panel in
   memory; it is never stored. A separate file because the page's
   Content-Security-Policy allows only same-origin scripts. */
(function () {
  function el(id) { return document.getElementById(id); }

  function row(label, value, mono) {
    return '<div class="flex flex-wrap justify-between gap-2 py-1 border-b border-slate-200/60 dark:border-slate-700/60">' +
      '<span class="text-slate-500 dark:text-slate-400">' + label + '</span>' +
      '<span class="font-bold break-all ' + (mono ? 'font-mono text-[11px]' : '') +
      ' text-slate-800 dark:text-slate-100 select-all">' + value + '</span></div>';
  }

  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function show(html) {
    var box = el("merchant-signup-result");
    if (!box) return;
    box.innerHTML = html;
    box.hidden = false;
  }

  function fail(message) {
    show('<div class="text-rose-600 dark:text-rose-400 font-bold">' + esc(message) + '</div>');
  }

  function handToCounts(key) {
    var input = el("merchant-key-input");
    var button = el("merchant-key-check");
    if (!input || !button) return;
    input.value = key;
    button.click();
  }

  function submit(event) {
    if (event) event.preventDefault();
    var name = (el("merchant-signup-name") || {}).value || "";
    var email = (el("merchant-signup-email") || {}).value || "";
    name = name.trim();
    email = email.trim();
    if (name.length < 2) { fail("Give the business a name of at least two characters."); return; }
    if (email.indexOf("@") < 1) { fail("An email address is required."); return; }

    var button = el("merchant-signup-submit");
    if (button) { button.disabled = true; button.textContent = "Registering..."; }

    fetch("https://omnirevive-os.onrender.com/api/v1/merchants/register", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({ name: name, email: email })
    })
      .then(function (r) {
        return r.json().then(function (body) { return { ok: r.ok, status: r.status, body: body }; });
      })
      .then(function (res) {
        var data = res.body && res.body.data ? res.body.data : null;
        if (!res.ok || !data) {
          var detail = res.body && (res.body.detail || (res.body.error && res.body.error.message));
          fail(detail || ("Registration was refused with " + res.status + "."));
          return;
        }
        show(
          '<div class="font-bold text-slate-800 dark:text-slate-100 pb-1">Registered. Keep these.</div>' +
          row("Merchant id", esc(data.merchant_id), true) +
          row("API key (shown once)", esc(data.api_key), true) +
          row("Webhook URL", esc(data.webhook_url), true) +
          row("Webhook secret", esc(data.webhook_secret), true) +
          '<div class="pt-2 text-slate-600 dark:text-slate-300">This merchant starts as test traffic. ' +
          'Point Razorpay\'s test webhook at the URL above with that secret, or sign a delivery yourself. ' +
          'Your own counts and queued retries are below.</div>'
        );
        handToCounts(data.api_key);
      })
      .catch(function (e) { fail("The page could not reach the service: " + e.message); })
      .then(function () {
        if (button) { button.disabled = false; button.textContent = "Register and get credentials"; }
      });
  }

  var form = el("merchant-signup-form");
  if (form) form.addEventListener("submit", submit);
})();
