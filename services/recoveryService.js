/**
 * OmniRevive-OS: Fast-Loop Recovery & Batch Ingestion Service
 */

import { safeApiCall, showToast } from "./apiClient.js?v=d541dc2bb5";
import { formatINR } from "../utils/formatters.js?v=896256e05d";
import { refreshAuditLedger } from "./auditService.js?v=d1bc291b51";
import { escapeHtml, sanitizeCsvCell } from "../utils/escapeHtml.js?v=82a69e794b";

export async function triggerFastLoopPipeline() {
  const errCode = document.querySelector("#fast-scenario-select")?.value || "GATEWAY_ERROR";
  const amount = parseFloat(document.querySelector("#fast-amount")?.value || 2499);
  const phone = document.querySelector("#fast-phone")?.value || "+91 98765 43210";
  const payId = document.querySelector("#fast-pay-id")?.value || "pay_9A12BC34DE";

  document.querySelectorAll('[data-src-id="fast-loop-btn"]').forEach(btn => {
    btn.disabled = true;
    btn.innerText = " Executing Recovery Pipeline...";
  });

  try {
    const data = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/simulate/failure", "POST", {
      payment_id: payId,
      amount: amount,
      error_code: errCode,
      error_description: errCode.replace(/_/g, " ").toLowerCase(),
      customer_phone: phone
    });

    // No invented fallbacks: a field the response does not carry reads as unknown.
    const orUnknown = (v) => (v === null || v === undefined || v === "" ? "n/a" : v);
    document.querySelectorAll('[data-src-id="res-rec-action"]').forEach(el => el.innerText = orUnknown(data.recommended_action_label));
    document.querySelectorAll('[data-src-id="res-retry-at"]').forEach(el => el.innerText = orUnknown(data.recommended_retry_at));
    // The optimizer ranks windows on a synthetic hazard profile; its probability is
    // not a measured outcome, so the tile says so instead of quoting the number.
    document.querySelectorAll('[data-src-id="res-success-prob"]').forEach(el => el.innerText = "not measured");
    document.querySelectorAll('[data-src-id="res-max-attempts"]').forEach(el => el.innerText = orUnknown(data.max_attempts));

    document.querySelectorAll('[data-src-id="dt-failure-class"]').forEach(el => el.innerText = data.failure_class);
    document.querySelectorAll('[data-src-id="dt-strategy"]').forEach(el => el.innerText = data.strategy);
    // The diagnosis reports a basis, not a calibrated confidence.
    document.querySelectorAll('[data-src-id="dt-confidence"]').forEach(el => el.innerText = data.confidence_label || "not measured");
    document.querySelectorAll('[data-src-id="dt-policy-result"]').forEach(el => el.innerText = data.policy_result);
    document.querySelectorAll('[data-src-id="dt-reason"]').forEach(el => el.innerText = data.reason);
    document.querySelectorAll('[data-src-id="trace-id-display"]').forEach(el => el.innerText = `(Trace ID: ${data.trace_id})`);

    if (data.decision_trace && data.decision_trace.length > 0) {
      const timelineHtml = data.decision_trace.map(t => {
        const isBlocked = t.status === "BLOCKED";
        const dotCls = isBlocked ? "bg-rose-500" : "bg-[#10b981]";
        return `
        <div class="relative">
          <span class="absolute -left-[21px] top-0.5 w-3 h-3 rounded-full ${dotCls} flex items-center justify-center text-[8px] text-white">${isBlocked ? '✕' : '✓'}</span>
          <div class="text-slate-400 mono text-[10px]">${escapeHtml(t.timestamp || '10:15:24')} <span class="text-amber-400/90">[Simulated]</span></div>
          <div class="text-white font-semibold text-xs">${escapeHtml(t.title || t.step)}</div>
          <div class="text-[11px] text-slate-400">${escapeHtml(t.details || '')}</div>
        </div>
      `;
      }).join('');
      document.querySelectorAll('[data-src-id="trace-timeline-list"]').forEach(el => el.innerHTML = timelineHtml);
    }

    refreshAuditLedger();
    showToast(` Recovery Pipeline Executed for ${payId}`, "success");
  } catch (err) {
    showToast("Pipeline Notice: " + err.message, "warning");
  } finally {
    document.querySelectorAll('[data-src-id="fast-loop-btn"]').forEach(btn => {
      btn.disabled = false;
      btn.innerText = " Ingest Webhook & Trigger Recovery Pipeline";
    });
  }
}

export async function inspectCardTokenAction() {
  const tokId = document.getElementById("token-insp-id")?.value || "tok_visa_vts_882910";
  const net = document.getElementById("token-insp-net")?.value || "VISA";
  const state = document.getElementById("token-insp-state")?.value || "CRYPTOGRAM_EXPIRED";

  try {
    const data = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/recovery/card-token/inspect", "POST", {
      token_id: tokId,
      network: net,
      state: state
    });

    const actionEl = document.getElementById("token-res-action");
    const retryEl = document.getElementById("token-res-retry");
    const faEl = document.getElementById("token-res-2fa");
    const outreachEl = document.getElementById("token-res-outreach");
    const descEl = document.getElementById("token-res-desc");
    const nextEl = document.getElementById("token-res-next");

    const action = data.recommended_remediation || data.remediation_action || (state === "ACTIVE" ? "HEALTHY_CRYPTOGRAM_READY" : "AUTOMATIC_TOKEN_REPROVISION");
    const canRetry = data.can_auto_retry !== undefined ? data.can_auto_retry : (data.retry_allowed_on_token !== undefined ? data.retry_allowed_on_token : (state === "ACTIVE" || state === "CRYPTOGRAM_EXPIRED"));
    const stepUp = data.step_up_2fa_required !== undefined ? data.step_up_2fa_required : (action === "STEP_UP_2FA_CONSENT" || state === "SUSPENDED");
    const outreach = data.customer_outreach_action || (state === "ACTIVE" ? "NONE (Token Healthy)" : (canRetry ? "DISPATCH_TOKEN_UPDATE_LINK" : "TRIGGER_WHATSAPP_RECOVERY"));
    const desc = data.remediation_description || data.revocation_reason || (state === "ACTIVE" ? "Card token and cryptogram are verified healthy with active 24h network validity." : "Token cryptogram expired; fresh dynamic cryptogram requested via card network API.");

    let nextActionText = "Acquire New Dynamic CVV";
    if (state === "ACTIVE") nextActionText = "Execute Direct Mandate Debit";
    else if (state === "SUSPENDED") nextActionText = "Prompt Customer for 2FA Step-Up";
    else if (state === "REVOKED") nextActionText = "Initiate Fallback UPI Mandate";
    else if (state === "DELETED") nextActionText = "Dispatch 1-Click Card Re-enrollment Link";

    if (actionEl) actionEl.innerText = action;
    if (retryEl) retryEl.innerText = canRetry ? (state === "ACTIVE" ? "YES (Immediate)" : "YES (Post-Reprovision)") : "NO";
    if (faEl) faEl.innerText = stepUp ? "YES" : "NO";
    if (outreachEl) outreachEl.innerText = outreach;
    if (descEl) descEl.innerText = desc;
    if (nextEl) nextEl.innerText = nextActionText;

    showToast(` Token [${tokId}] Inspected: ${action}`, "success");
  } catch (err) {
    console.error("Token inspection error", err);
    showToast("Token inspection error: " + err.message, "error");
  }
}

export function generateAndLoadSampleCsv() {
  const sampleRows = [
    { payment_id: "pay_bulk_001", amount: 2499.0, customer_phone: "+919876543210", error_code: "GATEWAY_ERROR", bank: "HDFC", customer_name: "Rahul Sharma" },
    { payment_id: "pay_bulk_002", amount: 1499.0, customer_phone: "+919876543211", error_code: "INSUFFICIENT_FUNDS", bank: "SBI", customer_name: "Priya Patel" },
    { payment_id: "pay_bulk_003", amount: 85000.0, customer_phone: "+919876543212", error_code: "CARD_EXPIRED", bank: "ICICI", customer_name: "TechCorp India" },
    { payment_id: "pay_bulk_004", amount: 3200.0, customer_phone: "+919876543213", error_code: "UPI_U30_DEGRADATION", bank: "SBI", customer_name: "Amit Kumar" },
    { payment_id: "pay_bulk_005", amount: 599.0, customer_phone: "+919876543214", error_code: "TOKEN_REVOKED", bank: "AXIS", customer_name: "Sneha Reddy" },
    { payment_id: "pay_bulk_006", amount: 12500.0, customer_phone: "+919876543215", error_code: "GATEWAY_TIMEOUT", bank: "HDFC", customer_name: "Vikram Singh" },
    { payment_id: "pay_bulk_007", amount: 45000.0, customer_phone: "+919876543216", error_code: "INSUFFICIENT_FUNDS", bank: "KOTAK", customer_name: "Nova Logistics" },
    { payment_id: "pay_bulk_008", amount: 1899.0, customer_phone: "+919876543217", error_code: "AUTHENTICATION_FAILED", bank: "PNB", customer_name: "Rohan Verma" },
    { payment_id: "pay_bulk_009", amount: 999.0, customer_phone: "+919876543218", error_code: "GATEWAY_ERROR", bank: "YESB", customer_name: "Deepa Gupta" },
    { payment_id: "pay_bulk_010", amount: 24999.0, customer_phone: "+919876543219", error_code: "CARD_TOKEN_CRYPTOGRAM_INVALID", bank: "HDFC", customer_name: "Aarav Nair" }
  ];

  processBatchJsonItems(sampleRows);
  showToast(" Loaded sample batch CSV (10 transactions)!", "success");
}

// CSV ingestion: a row missing a field the engine needs is reported back to the
// operator instead of being filled in with a made-up value.
const BULK_CSV_COLUMNS = {
  payment_id: ["payment_id", "paymentid", "transaction_id", "txn_id", "order_id"],
  amount: ["amount", "amount_inr", "txn_amount", "value"],
  customer_phone: ["customer_phone", "phone", "mobile", "customer_mobile"],
  error_code: ["error_code", "errorcode", "failure_code", "error"],
  bank: ["bank", "bank_code", "issuer"],
  customer_name: ["customer_name", "name", "customer"]
};

function parseBulkCsvLine(line) {
  const cells = [];
  let cell = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (inQuotes) {
      if (ch === '"' && line[i + 1] === '"') { cell += '"'; i += 1; }
      else if (ch === '"') inQuotes = false;
      else cell += ch;
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      cells.push(cell.trim());
      cell = "";
    } else {
      cell += ch;
    }
  }
  cells.push(cell.trim());
  return cells;
}

function mapBulkCsvHeaders(headerCells) {
  const normalized = headerCells.map((h) => h.trim().toLowerCase());
  const index = {};
  Object.entries(BULK_CSV_COLUMNS).forEach(([field, aliases]) => {
    index[field] = normalized.findIndex((h) => aliases.includes(h));
  });
  return index;
}

export async function handleBulkCsvFileSelected(e) {
  const file = e.target.files?.[0];
  if (!file) return;

  const countEl = document.getElementById("bulk-table-count");
  const reader = new FileReader();
  reader.onload = async function (evt) {
    const text = evt.target.result;
    const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
    if (lines.length < 2) {
      showToast("CSV needs a header row and at least one data row.", "error");
      return;
    }

    const columnIndex = mapBulkCsvHeaders(parseBulkCsvLine(lines[0]));
    const requiredColumns = ["payment_id", "amount", "customer_phone", "error_code"];
    const missingColumns = requiredColumns.filter((field) => columnIndex[field] < 0);
    if (missingColumns.length) {
      showToast(`CSV is missing required column(s): ${missingColumns.join(", ")}.`, "error");
      if (countEl) countEl.innerText = `Import stopped: missing ${missingColumns.join(", ")}`;
      return;
    }

    const items = [];
    const skipped = [];

    for (let i = 1; i < lines.length; i += 1) {
      const cells = parseBulkCsvLine(lines[i]);
      const pick = (field) => {
        const at = columnIndex[field];
        return at >= 0 && at < cells.length ? cells[at] : "";
      };

      const paymentId = pick("payment_id");
      const amountText = pick("amount").replace(/[\u20b9,\s]/g, "");
      const amount = Number(amountText);
      const phone = pick("customer_phone");
      const errorCode = pick("error_code");

      const problems = [];
      if (!paymentId) problems.push("payment_id");
      if (!amountText || !Number.isFinite(amount) || amount <= 0) problems.push("amount");
      if (phone.replace(/\D/g, "").length < 10) problems.push("customer_phone");
      if (!errorCode) problems.push("error_code");
      if (problems.length) {
        skipped.push({ line: i + 1, problems });
        continue;
      }

      const item = {
        payment_id: paymentId,
        amount: amount,
        customer_phone: phone,
        error_code: errorCode
      };
      const bank = pick("bank");
      if (bank) item.bank_code = bank;
      items.push(item);
    }

    if (!items.length) {
      const first = skipped[0];
      showToast(`No usable rows. Line ${first.line} is missing ${first.problems.join(", ")}.`, "error");
      if (countEl) countEl.innerText = `Rejected ${skipped.length} row(s); nothing was sent to the engine`;
      return;
    }

    const accepted = await processBatchJsonItems(items);
    if (!accepted) {
      if (countEl) countEl.innerText = `${items.length} row(s) ready; the engine did not confirm the batch`;
      return;
    }

    if (skipped.length) {
      const detail = skipped.slice(0, 3).map((s) => `line ${s.line} (${s.problems.join(", ")})`).join("; ");
      showToast(`Processed ${items.length} rows. Skipped ${skipped.length}: ${detail}${skipped.length > 3 ? "; …" : ""}.`, "warning");
      if (countEl) countEl.innerText = `${countEl.innerText} · ${skipped.length} row(s) skipped for missing fields`;
    } else {
      showToast(`Processed ${items.length} CSV transactions in batch.`, "success");
    }
  };
  reader.readAsText(file);
}

export async function processBatchJsonItems(items) {
  try {
    const res = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/recovery/batch-json", "POST", { items: items });
    window.latestBatchData = res;
    renderBatchResults(res);
    return true;
  } catch (err) {
    console.error("Batch processing error", err);
    showToast(err?.message || "The batch was not confirmed.", "error");
    return false;
  }
}

export function renderBatchResults(data) {
  const totalEl = document.getElementById("bulk-kpi-total");
  const atRiskEl = document.getElementById("bulk-kpi-at-risk");
  const recEl = document.getElementById("bulk-kpi-recovered");
  const delEl = document.getElementById("bulk-kpi-delayed");
  const linksEl = document.getElementById("bulk-kpi-links");
  const latEl = document.getElementById("bulk-kpi-latency");
  const countEl = document.getElementById("bulk-table-count");

  const items = data.items || [];
  const totalProcessed = data.total_processed ?? data.total_ingested ?? items.length;
  const totalAtRiskGmv = data.total_batch_gmv_inr ?? data.total_at_risk_gmv ?? 0;
  const expectedRecoveryGmv = data.projected_recovery_gmv_inr ?? data.expected_recovery_gmv ?? 0;
  const delayedCount = data.delayed_retries_scheduled ?? items.filter(i => i.strategy === "DELAYED_RETRY").length;
  const linksCount = data.direct_recovery_links_dispatched ?? items.filter(i => i.strategy === "DISPATCH_PAYMENT_LINK").length;

  if (totalEl) totalEl.innerText = totalProcessed;
  if (atRiskEl) atRiskEl.innerText = `₹${Number(totalAtRiskGmv).toLocaleString('en-IN')}`;
  if (recEl) recEl.innerText = `₹${Number(expectedRecoveryGmv).toLocaleString('en-IN')}`;
  if (delEl) delEl.innerText = delayedCount;
  if (linksEl) linksEl.innerText = linksCount;
  if (latEl) latEl.innerText = Number.isFinite(data.processing_time_ms) ? `${data.processing_time_ms.toFixed(1)}ms` : "n/a";
  if (countEl) countEl.innerText = items.length ? `Showing ${items.length} diagnosed transactions` : "No batch uploaded yet";

  const tbody = document.getElementById("bulk-table-body");
  if (tbody && items.length > 0) {
    tbody.innerHTML = items.map(item => {
      const retryMins = item.retry_delay_minutes;
      const retryLabel = item.scheduled_retry_at || (retryMins > 0 ? `+${retryMins}m (Weibull)` : 'Immediate (+0m)');
      return `
      <tr class="hover:bg-[#081224] transition-colors">
        <td class="p-2.5 text-white font-medium">${escapeHtml(item.payment_id)}</td>
        <td class="p-2.5 text-emerald-400 font-bold">₹${Number(item.amount || 0).toLocaleString('en-IN')}</td>
        <td class="p-2.5 text-slate-300">${escapeHtml(item.bank_code || item.bank || 'n/a')}</td>
        <td class="p-2.5 text-sky-400">${escapeHtml(item.failure_class)}</td>
        <td class="p-2.5 text-slate-200">${escapeHtml(item.strategy)}</td>
        <td class="p-2.5 text-slate-300">${escapeHtml(item.action_status || item.action || 'SCHEDULED')}</td>
        <td class="p-2.5 text-purple-300">${escapeHtml(retryLabel)}</td>
        <td class="p-2.5 text-slate-300">${item.confidence == null ? "not scored" : Number(item.confidence).toFixed(2)}</td>
        <td class="p-2.5"><span class="px-2 py-0.5 rounded text-[10px] font-bold bg-[#063b22] text-[#10b981]">${escapeHtml(item.policy_verdict || item.policy_result || 'ALLOWED')}</span></td>
      </tr>
    `;
    }).join("");
  }
}

export function exportBatchResolutionCsv() {
  if (!window.latestBatchData || !window.latestBatchData.items) {
    showToast("No batch results to export. Load sample or upload CSV first.", "error");
    return;
  }

  const headers = ["payment_id", "amount", "bank", "failure_class", "strategy", "action", "scheduled_retry_at", "confidence", "policy_result"];
  const csvRows = [headers.join(",")];

  window.latestBatchData.items.forEach(it => {
    csvRows.push([
      sanitizeCsvCell(it.payment_id),
      it.amount,
      sanitizeCsvCell(it.bank || it.bank_code || ""),
      sanitizeCsvCell(it.failure_class),
      sanitizeCsvCell(it.strategy),
      sanitizeCsvCell(it.action),
      sanitizeCsvCell(it.scheduled_retry_at || "Immediate"),
      it.confidence,
      sanitizeCsvCell(it.policy_result)
    ].join(","));
  });

  const blob = new Blob([csvRows.join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `omnirevive_batch_resolution_${Date.now()}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  showToast("Exported batch resolution results to CSV", "success");
}

