/**
 * OmniRevive-OS — Copilot modes that do their own job.
 *
 * Ask answers, Investigate diagnoses a real ledger record, Explain teaches a
 * mechanism, Explore keeps the guided tour. Investigate is the first one built:
 * it reads /api/v1/audit/events and shows only what those blocks actually carry,
 * with the source field named on every block.
 *
 * Loaded after main.js, so the controller's pill rendering stays untouched; this
 * file only adds the panel body for the modes it owns.
 */
(function () {
  "use strict";

  var HISTORY = function () { return document.getElementById("copilot-chat-history"); };
  var OWNED = { Investigate: true, Ask: true, Explain: true };

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function shortHash(h) {
    if (typeof h !== "string" || !/^[0-9a-f]{64}$/i.test(h)) return null;
    return h.slice(0, 12) + "…" + h.slice(-4);
  }

  function block(title, rows, evidence) {
    var body = rows.map(function (r) {
      return '<div class="cpm-row"><span class="cpm-k">' + esc(r[0]) + '</span><span class="cpm-v">' + r[1] + "</span></div>";
    }).join("");
    return '<div class="cpm-block"><div class="cpm-block-title">' + esc(title) + "</div>" + body +
      (evidence ? '<div class="cpm-evidence">Source: ' + evidence + "</div>" : "") + "</div>";
  }

  var META = {
    Investigate: { purpose: "Runs a diagnostic on one recorded payment failure and names the source of every field.",
      ph: "Payment id, trace id or event id — leave blank for the last failure", cta: "Run diagnostic", form: "runInvestigate" },
    Ask: { purpose: "Answers a question from this deployment's own records, in a few lines, or says what it would need.",
      ph: "e.g. why did pay_9A12BC34DE fail? · is the ledger chain valid? · how many failures are recorded?", cta: "Ask", form: "runAsk" },
    Explain: { purpose: "Teaches a mechanism this app uses, with a worked example from its own data.",
      ph: "payment rail · chaos switch · merkle certificate · retry backoff", cta: "Explain", form: "runExplain" }
  };

  function shell(inner, mode) {
    var m = META[mode || "Investigate"];
    return '<div class="cpm-panel">' +
      '<div class="cpm-head"><span class="cpm-title">' + esc(mode || "Investigate") + '</span>' +
      '<span class="cpm-purpose">' + esc(m.purpose) + '</span></div>' +
      '<form class="cpm-subject" onsubmit="OmniCopilotModes.' + m.form + '(event)">' +
      '<input id="cpm-input" class="cpm-input" type="text" autocomplete="off" ' +
      'placeholder="' + esc(m.ph) + '" aria-label="' + esc(mode || "Investigate") + ' input">' +
      '<button class="cpm-run" type="submit">' + esc(m.cta) + '</button></form>' +
      inner + "</div>";
  }

  function notice(title, text, action) {
    return '<div class="cpm-block cpm-block-empty"><div class="cpm-block-title">' + esc(title) + "</div>" +
      '<div class="cpm-note">' + esc(text) + "</div>" +
      (action ? '<div class="cpm-evidence">' + esc(action) + "</div>" : "") + "</div>";
  }

  async function loadEvents(limit) {
    var res = await fetch("/api/v1/audit/events?limit=" + limit, {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      signal: AbortSignal.timeout(8000)
    });
    if (!res.ok) throw new Error("The audit ledger answered " + res.status + ".");
    var payload = await res.json();
    var events = payload && payload.data && payload.data.events;
    if (!Array.isArray(events)) throw new Error("The ledger returned no event list.");
    return events;
  }

  function pick(events, subject) {
    var s = String(subject || "").trim().toLowerCase();
    if (!s) return events[0] || null;
    for (var i = 0; i < events.length; i++) {
      var e = events[i];
      var hay = [e.payment_id, e.trace_id, e.event_id, e.sequence_id && String(e.sequence_id)];
      for (var j = 0; j < hay.length; j++) {
        if (hay[j] && String(hay[j]).toLowerCase().indexOf(s) !== -1) return e;
      }
    }
    return null;
  }

  function renderEvent(e, subject) {
    var d = e.decision || {};
    var gw = e.gateway_result || {};
    var blockRef = "block #" + esc(e.sequence_id) + " (" + esc(e.event_id || "no event id") + ")";
    var hash = shortHash(e.current_hash);
    var out = [];

    out.push(block("Subject", [
      ["Payment", esc(e.payment_id || "not recorded in this block")],
      ["Trace", esc(e.trace_id || "not recorded in this block")],
      ["Event", esc(e.event_type || "not recorded in this block")],
      ["Recorded", esc(e.timestamp ? new Date(Number(e.timestamp) * 1000).toLocaleString() : "not recorded in this block")]
    ], blockRef + ", fields payment_id, trace_id, event_type, timestamp"));

    var railBits = [];
    if (gw.provider) railBits.push(esc(gw.provider));
    if (gw.mode) railBits.push("mode " + esc(gw.mode));
    out.push(block("Rail", [
      ["Provider", railBits.length ? railBits.join(" · ") : "not recorded in this block"],
      ["Gateway success", gw.success === undefined ? "not recorded in this block" : esc(String(gw.success))]
    ], blockRef + ", field gateway_result" + (railBits.length ? "" : " (the block carries no provider field)")));

    var attemptFields = [];
    if (d.attempt !== undefined) attemptFields.push(["Attempt", esc(d.attempt)]);
    if (d.retry_count !== undefined) attemptFields.push(["Retry count", esc(d.retry_count)]);
    if (d.max_attempts !== undefined) attemptFields.push(["Retry budget", esc(d.max_attempts)]);
    out.push(block("Attempts", attemptFields.length ? attemptFields.concat([
      ["Strategy", esc(d.recommended_strategy || "not recorded in this block")]
    ]) : [
      ["Retry count", "this block records no attempt count"],
      ["Strategy", esc(d.recommended_strategy || "not recorded in this block")]
    ], blockRef + ", field decision" + (attemptFields.length ? "" : " (no attempt or retry_count key present)")));

    out.push(block("Decision trail", [
      ["Policy verdict", esc(e.policy_verdict || "not recorded in this block")],
      ["Cedar decision", esc(d.cedar_decision || "not recorded in this block")],
      ["Policy id", esc(d.cedar_policy_id || "not recorded in this block")],
      ["Action taken", esc(e.action_taken || "not recorded in this block")],
      ["Block hash", hash ? '<span class="cpm-mono" title="' + esc(e.current_hash) + '">' + esc(hash) + "</span>" : "not recorded in this block"],
      ["Previous hash", shortHash(e.prev_hash) ? '<span class="cpm-mono" title="' + esc(e.prev_hash) + '">' + esc(shortHash(e.prev_hash)) + "</span>" : "genesis block"]
    ], blockRef + ", fields policy_verdict, decision.cedar_*, action_taken, current_hash, prev_hash"));

    out.push(block("Cause", [
      ["Failure class", esc(e.failure_class || "not recorded in this block")],
      ["Error code", esc(d.raw_error_code || "not recorded in this block")],
      ["Reason codes", (Array.isArray(d.reason_codes) && d.reason_codes.length) ? esc(d.reason_codes.join(", ")) : "not recorded in this block"]
    ], blockRef + ", fields failure_class, decision.raw_error_code, decision.reason_codes"));

    out.push(block("Conclusion", [
      ["Outcome", esc(e.action_taken || "not recorded in this block")],
      ["Human required", d.requires_human === undefined ? "not recorded in this block" : (d.requires_human ? "yes" : "no")],
      ["Diagnosis", esc(d.diagnostic_summary || "not recorded in this block")]
    ], blockRef + ", fields action_taken, decision.requires_human, decision.diagnostic_summary"));

    if (subject && String(subject).trim()) {
      out.unshift('<div class="cpm-note cpm-note-subject">Matched on “' + esc(String(subject).trim()) + '”.</div>');
    }
    return out.join("");
  }

  async function runInvestigate(ev) {
    if (ev && ev.preventDefault) ev.preventDefault();
    var box = HISTORY();
    if (!box) return;
    var input = document.getElementById("cpm-input");
    var subject = input ? input.value : "";
    box.innerHTML = shell('<div class="cpm-block"><div class="cpm-block-title">Reading the ledger…</div>' +
      '<div class="cpm-note">Fetching recorded audit blocks.</div></div>', "Investigate");
    var target = HISTORY();
    if (target) target.innerHTML = shell('<div class="cpm-block"><div class="cpm-block-title">Reading the ledger…</div></div>', "Investigate");
    try {
      var events = await loadEvents(50);
      var host = HISTORY();
      if (!host) return;
      if (!events.length) {
        host.innerHTML = shell(notice(
          "No failure recorded yet",
          "The audit ledger holds no blocks, so there is nothing to diagnose. Investigate reads only what the ledger holds and will not describe a payment that was never recorded.",
          "To produce one: open Fast Loop and run Simulate failure (or POST /api/v1/simulate/failure). The next run of this diagnostic reads that block."
        ));
        return;
      }
      var e = pick(events, subject);
      if (!e) {
        // A miss gets its own state and nothing else. Showing a different payment's
        // diagnosis here would read as the answer to the id that was asked about.
        host.innerHTML = shell(notice(
          "No record for " + String(subject).trim() + " in the ledger",
          "The ledger holds " + events.length + " block" + (events.length === 1 ? "" : "s") +
          " and none of them carry that id. Nothing is shown in its place, because a diagnosis of a different payment is not an answer about this one.",
          "To produce a record for it: open Fast Loop and run Simulate failure, or POST /api/v1/simulate/failure. To read the blocks that do exist, clear the field and run again."
        ));
        return;
      }
      host.innerHTML = shell(renderEvent(e, subject));
    } catch (err) {
      var h2 = HISTORY();
      if (h2) h2.innerHTML = shell(notice(
        "Ledger unavailable",
        (err && err.message) || "The audit ledger could not be read.",
        "Nothing was inferred from this. Retry once the ledger answers, or open Audit Ledger to check the chain directly."
      ));
    }
  }

  // ---- Ask: a direct answer from real records, or an explicit "cannot" ----
  async function loadVerify() {
    var res = await fetch("/api/v1/audit/verify", { headers: { Accept: "application/json" }, credentials: "same-origin", signal: AbortSignal.timeout(8000) });
    if (!res.ok) throw new Error("The ledger answered " + res.status + ".");
    var payload = await res.json();
    var d = payload && payload.data;
    if (!d || typeof d.valid !== "boolean") throw new Error("The ledger returned no verification result.");
    return d;
  }

  function tokens(q) {
    return String(q || "").toLowerCase().split(/[^a-z0-9_.:-]+/).filter(function (t) { return t.length >= 5; });
  }

  function eventLine(e) {
    var d = e.decision || {};
    var when = e.timestamp ? new Date(Number(e.timestamp) * 1000).toLocaleString() : "an unrecorded time";
    return esc(e.payment_id || e.trace_id || e.event_id) + " failed with " + esc(e.failure_class || "an unrecorded failure class") +
      (d.raw_error_code ? " (" + esc(d.raw_error_code) + ")" : "") + ", recorded " + esc(when) +
      ". Action taken: " + esc(e.action_taken || "not recorded") + ".";
  }

  function renderAnswer(q, events, verify) {
    var s = String(q || "").toLowerCase();
    var hit = null;
    var toks = tokens(q);
    for (var i = 0; i < toks.length && !hit; i++) hit = pick(events, toks[i]);

    if (hit) {
      var ref = "block #" + esc(hit.sequence_id) + " (" + esc(hit.event_id) + ")";
      return block("Answer", [["Record", eventLine(hit)]], ref + ", fields payment_id, failure_class, decision.raw_error_code, action_taken, timestamp");
    }
    if (/chain|ledger|audit|integrity|tamper/.test(s)) {
      return block("Answer", [
        ["Chain valid", verify.valid ? "yes" : "no"],
        ["Blocks", esc(String(verify.total_events))],
        ["Head hash", shortHash(verify.latest_head_hash) ? '<span class="cpm-mono">' + esc(shortHash(verify.latest_head_hash)) + "</span>" : "none"]
      ], "/api/v1/audit/verify, fields valid, total_events, latest_head_hash");
    }
    if (/how many|count|number of|total/.test(s)) {
      return block("Answer", [
        ["Failures recorded", esc(String(events.length)) + (events.length === 50 ? " (the newest 50; the ledger may hold more)" : "")],
        ["Chain blocks", esc(String(verify.total_events))]
      ], "newest page of /api/v1/audit/events and /api/v1/audit/verify");
    }
    if (/last|latest|recent|newest/.test(s) && events.length) {
      return block("Answer", [["Last failure", eventLine(events[0])]],
        "block #" + esc(events[0].sequence_id) + " (" + esc(events[0].event_id) + ")");
    }
    return block("Not answerable from this deployment's data", [
      ["Question", esc(String(q || "").trim())],
      ["What it can answer", "a payment, trace or event id; whether the audit chain is valid; how many failures are recorded; the last recorded failure"]
    ], "no ledger field or endpoint backs an answer to this question, so none is given");
  }

  async function runAsk(ev) {
    if (ev && ev.preventDefault) ev.preventDefault();
    var input = document.getElementById("cpm-input");
    var q = input ? input.value : "";
    var host = HISTORY();
    if (!host) return;
    if (!String(q).trim()) {
      host.innerHTML = shell(notice("Ask a question", "Type what you want to know about this deployment's payments or ledger, then press Ask.", "Answers come only from the audit ledger and its verification endpoint."), "Ask");
      return;
    }
    host.innerHTML = shell('<div class="cpm-block"><div class="cpm-block-title">Reading the ledger…</div></div>', "Ask");
    try {
      var events = await loadEvents(50);
      var verify = await loadVerify();
      var h = HISTORY();
      if (h) h.innerHTML = shell(renderAnswer(q, events, verify), "Ask");
    } catch (err) {
      var h2 = HISTORY();
      if (h2) h2.innerHTML = shell(notice("Records unavailable", (err && err.message) || "The ledger could not be read.", "Nothing was inferred from this."), "Ask");
    }
  }

  // ---- Explain: teaching a mechanism, with a worked example from real data ----
  var TOPICS = {
    rail: { name: "Payment rail", what: "A payment rail is the path a card or account payment takes between the merchant, the gateway and the issuing bank. Each hop can fail on its own, and the failure class tells you which hop gave way.",
      use: "OmniRevive reads the gateway result on every record to name the provider and mode that carried the attempt, so a diagnosis points at a rail rather than at the merchant.",
      pick: function (e, v) { var gw = (e && e.gateway_result) || {}; return gw.provider ? (gw.provider + (gw.mode ? " · " + gw.mode : "")) : null; } },
    "chaos switch": { name: "Chaos switch", what: "A chaos switch injects a controlled failure on purpose so the recovery path can be exercised before a real incident does it for you.",
      use: "The Fast Loop view has a failure simulator that writes a real block to the audit ledger. Everything Investigate diagnoses comes from records a run like that produced.",
      pick: function () { return null; } },
    merkle: { name: "Merkle audit certificate", what: "A Merkle chain links each record to the one before it by hash. Changing any earlier record changes every hash after it, so verification is a single pass instead of a full re-audit.",
      use: "Each ledger block stores its own SHA-256 and the hash of its predecessor. The verify endpoint walks the chain and reports whether it still holds.",
      pick: function (e, v) { return v && v.latest_head_hash ? "chain head " + shortHash(v.latest_head_hash) + " over " + v.total_events + " block(s)" : null; } },
    "retry backoff": { name: "Retry backoff", what: "Retry backoff spaces out repeated attempts so a struggling bank or switch is not hit again immediately. The spacing widens with each attempt and is capped by a budget.",
      use: "OmniRevive records the strategy it chose on the block itself, so the backoff in force for a payment is readable after the fact rather than assumed.",
      pick: function (e) { var d = (e && e.decision) || {}; return d.recommended_strategy ? "strategy " + d.recommended_strategy : null; } }
  };

  function topicFor(q) {
    var s = String(q || "").toLowerCase();
    if (/rail|gateway|switch path/.test(s)) return "rail";
    if (/chaos|simulat|inject/.test(s)) return "chaos switch";
    if (/merkle|hash|chain|certificate/.test(s)) return "merkle";
    if (/backoff|retry|attempt|retries/.test(s)) return "retry backoff";
    return null;
  }

  function renderExplain(q, events, verify) {
    var key = topicFor(q);
    if (!key) {
      return block("Topics it can teach", [
        ["Payment rail", "how a payment travels and which hop failed"],
        ["Chaos switch", "how a controlled failure produces a real record"],
        ["Merkle audit certificate", "how the hash chain proves the ledger was not rewritten"],
        ["Retry backoff", "how retry spacing and budget work"]
      ], "these are the mechanisms this app implements and records; ask about one of them by name");
    }
    var t = TOPICS[key];
    var newest = events && events[0];
    var example = t.pick(newest, verify);
    var rows = [["What it is", esc(t.what)], ["How this app uses it", esc(t.use)]];
    rows.push(["Worked example", example ? esc(example) + (newest ? " — from block #" + esc(newest.sequence_id) : "") :
      "no recorded block carries this yet, so there is no worked example to show"]);
    return block(t.name, rows, newest ? "block #" + esc(newest.sequence_id) + " (" + esc(newest.event_id) + ") and /api/v1/audit/verify" : "/api/v1/audit/verify");
  }

  async function runExplain(ev) {
    if (ev && ev.preventDefault) ev.preventDefault();
    var input = document.getElementById("cpm-input");
    var q = input ? input.value : "";
    var host = HISTORY();
    if (!host) return;
    host.innerHTML = shell('<div class="cpm-block"><div class="cpm-block-title">Gathering the app\'s own data…</div></div>', "Explain");
    var events = [];
    var verify = null;
    try { events = await loadEvents(20); } catch (e) { events = []; }
    try { verify = await loadVerify(); } catch (e) { verify = null; }
    var h = HISTORY();
    if (h) h.innerHTML = shell(renderExplain(q, events, verify), "Explain");
  }

  window.OmniCopilotModes = { runInvestigate: runInvestigate, runAsk: runAsk, runExplain: runExplain };

  function afterMode(mode) {
    if (!OWNED[mode]) return;
    var box = HISTORY();
    if (!box) return;
    if (mode === "Ask") { runAsk(); return; }
    if (mode === "Explain") { runExplain(); return; }
    if (!box.querySelector(".cpm-panel")) runInvestigate();
  }

  function wrap() {
    var original = window.setCopilotMode;
    if (typeof original !== "function" || original.__cpmWrapped) return false;
    var wrapped = function (mode) {
      var r = original.apply(this, arguments);
      try { afterMode(mode); } catch (e) { /* the controller's render stands */ }
      return r;
    };
    wrapped.__cpmWrapped = true;
    window.setCopilotMode = wrapped;
    return true;
  }

  // The pills carry inline onclick handlers, and the controller renders its hero
  // card synchronously inside them. A click listener that runs one tick later
  // keeps this panel as the last write for the modes this file owns.
  function bindPills() {
    ["ask", "investigate", "explain", "explore"].forEach(function (key) {
      var btn = document.getElementById("copilot-mode-" + key);
      if (!btn || btn.__cpmBound) return;
      btn.__cpmBound = true;
      btn.addEventListener("click", function () {
        var mode = btn.innerText.trim() || key;
        if (!OWNED[mode]) return;
        setTimeout(function () { afterMode(mode); }, 30);
      });
    });
  }

  function boot() {
    wrap();
    bindPills();
  }
  boot();
  if (document.readyState !== "complete") {
    window.addEventListener("load", boot);
  }
  var tries = 0;
  var t = setInterval(function () {
    boot();
    if ((window.setCopilotMode && window.setCopilotMode.__cpmWrapped) || ++tries > 40) clearInterval(t);
  }, 150);
})();
