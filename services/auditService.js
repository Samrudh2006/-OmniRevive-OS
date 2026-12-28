/**
 * OmniRevive-OS: SHA-256 Chained Cryptographic Audit Ledger Service
 */

import { safeApiCall, showToast } from "./apiClient.js?v=d541dc2bb5";
import { escapeHtml } from "../utils/escapeHtml.js?v=82a69e794b";

const ROW_TARGETS = '#audit-table-rows, [data-src-id="audit-table-rows"]';
const STATUS_TARGETS = '#chain-status-badge, #audit-verification-status, [data-src-id="chain-status-badge"], [data-src-id="audit-verification-status"]';

/* The merchant key, when the visitor has pasted one, is what the ledger reads
   with. It is read from the field and sent on this request only; the page never
   stores it. Without it the ledger answers 401 and says so in words, because the
   records belong to a merchant and not to whoever loads the page. */
function merchantKeyHeaders() {
  const input = document.getElementById("merchant-key-input");
  const key = input && input.value ? String(input.value).trim() : "";
  return key ? { "X-API-Key": key, Accept: "application/json" } : { Accept: "application/json" };
}

function setAuditStatus(text, state) {
  const color = { valid: "text-emerald-400", broken: "text-rose-400", neutral: "text-slate-400" }[state];
  document.querySelectorAll(STATUS_TARGETS).forEach(el => {
    el.textContent = text;
    el.classList.remove("text-emerald-400", "text-rose-400", "text-slate-400");
    el.classList.add(color);
  });
}

async function getAuditVerification() {
  const data = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/audit/verify");
  if (typeof data.valid !== "boolean") throw new Error("The ledger returned no verification result.");
  if (data.valid && (!Number.isInteger(data.total_events) || data.total_events < 0 ||
    typeof data.latest_head_hash !== "string" || !/^[0-9a-f]{64}$/i.test(data.latest_head_hash))) {
    throw new Error("The ledger returned incomplete verification details.");
  }
  return data;
}

export async function verifyAuditLedgerIntegrity(options = {}) {
  setAuditStatus("Checking ledger…", "neutral");
  try {
    const data = await getAuditVerification();
    if (data.valid) {
      const count = `${data.total_events} ${data.total_events === 1 ? "block" : "blocks"}`;
      setAuditStatus(data.total_events === 0 ? "Verified: empty chain (genesis only)" : `Verified: ${count}`, "valid");
    } else {
      const brokenAt = Number.isInteger(data.broken_at_sequence) ? ` at block ${data.broken_at_sequence}` : "";
      setAuditStatus(`Chain broken${brokenAt}`, "broken");
    }
    return data;
  } catch (err) {
    setAuditStatus("Verification unavailable", "neutral");
    if (!options.quiet) showToast(err.message, "error");
  }
}

export async function fetchAuditEvents(limit = 8) {
  try {
    const data = await safeApiCall(`https://omnirevive-os.onrender.com/api/v1/audit/events?limit=${limit}`, "GET", null, merchantKeyHeaders());
    return data?.events || [];
  } catch (err) {
    console.error("fetchAuditEvents failed", err);
    return [];
  }
}

function outcomeCell(event) {
  const raw = event?.gateway_result?.status;
  if (raw === undefined || raw === null || raw === "") {
    return '<span class="text-slate-500 dark:text-slate-400">, </span>';
  }
  return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#ecfdf5] dark:bg-[#063b22] text-[#047857] dark:text-[#10b981] border border-[#a7f3d0] dark:border-[#0e5c36]">${escapeHtml(String(raw).toUpperCase())}</span>`;
}

function showLedgerMessage(message) {
  document.querySelectorAll(ROW_TARGETS).forEach(el => {
    el.innerHTML = `<tr><td colspan="11" class="p-3 text-slate-400">${escapeHtml(message)}</td></tr>`;
  });
}

export async function refreshAuditLedger() {
  try {
    const data = await safeApiCall("https://omnirevive-os.onrender.com/api/v1/audit/events?limit=8", "GET", null, merchantKeyHeaders());
    if (data.events && data.events.length > 0) {
      const rowsHtml = data.events.map((e) => {
        const dateStr = new Date(e.timestamp * 1000).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
        const timeStr = new Date(e.timestamp * 1000).toLocaleTimeString('en-GB');
        const hashShort = e.current_hash ? `${e.current_hash.slice(0, 4)}...${e.current_hash.slice(-6)}` : ', ';
        const traceShort = e.trace_id ? (e.trace_id.length > 10 ? e.trace_id.slice(0, 10) + '...' : e.trace_id) : ', ';
        
        return `
          <tr class="hover:bg-slate-100 dark:hover:bg-[#0c1b36] border-b border-slate-200 dark:border-slate-800 transition-colors text-xs">
            <td class="p-2.5 text-slate-500 dark:text-slate-400 font-mono">${escapeHtml(e.sequence_id ?? ', ')}</td>
            <td class="p-2.5 text-slate-700 dark:text-slate-300">${escapeHtml(dateStr)}, ${escapeHtml(timeStr)}</td>
            <td class="p-2.5 text-slate-700 dark:text-slate-300 font-medium">${escapeHtml(e.event_type)}</td>
            <td class="p-2.5 text-slate-900 dark:text-white font-medium">${escapeHtml(e.payment_id)}</td>
            <td class="p-2.5 text-[#0c55ea] dark:text-[#2bb5e6] font-mono">${escapeHtml(traceShort)}</td>
            <td class="p-2.5 text-slate-900 dark:text-white">${escapeHtml(e.decision?.strategy ?? e.decision?.recommended_strategy ?? ', ')}</td>
            <td class="p-2.5 text-slate-600 dark:text-slate-300">${escapeHtml(e.decision?.confidence ?? ', ')}</td>
            <td class="p-2.5"><span class="text-[#047857] dark:text-[#10b981] font-bold">${escapeHtml(e.policy_verdict)}</span></td>
            <td class="p-2.5 text-slate-700 dark:text-slate-200">${escapeHtml(e.action_taken)}</td>
            <td class="p-2.5">${outcomeCell(e)}</td>
            <td class="p-2.5 text-slate-500 dark:text-slate-400 font-mono">${escapeHtml(hashShort)}</td>
          </tr>
        `;
      }).join('');

      document.querySelectorAll(ROW_TARGETS).forEach(el => el.innerHTML = rowsHtml);
    } else if (Array.isArray(data.events)) {
      showLedgerMessage("No ledger events recorded.");
    } else {
      showLedgerMessage("Ledger events unavailable.");
    }
  } catch (err) {
    const message = String(err && err.message ? err.message : "");
    showLedgerMessage(/merchant-scoped|401/i.test(message)
      ? "The ledger is merchant-scoped: register in the Start section, then paste your merchant API key in the merchant panel, and the rows below become your own."
      : message);
  }
}

export async function refreshAuditPanel() {
  await verifyAuditLedgerIntegrity({ quiet: true });
  await refreshAuditLedger();
}

export async function downloadAuditCertificate() {
  try {
    const data = await getAuditVerification();
    if (!data.valid) throw new Error("The ledger must pass verification before you can export proof.");
    const cert = {
      title: "OmniRevive-OS Cryptographic Continuity & Zero-Trust Audit Certificate",
      generated_at: new Date().toISOString(),
      standard: "SHA-256 Sequential Merkle Hash Chaining",
      verification_result: data.history && data.history.begins_at_current_process_start
        ? "VERIFIED_AUTHENTIC_FOR_THE_RECORDS_HELD" : "VERIFIED_AUTHENTIC",
      history_scope: data.history || null,
      total_blocks_evaluated: data.total_events,
      genesis_block_hash: "0000000000000000000000000000000000000000000000000000000000000000",
      head_block_hash: data.latest_head_hash
    };

    const blob = new Blob([JSON.stringify(cert, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `omnirevive_audit_certificate_${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast(" Forensic Audit Certificate Downloaded", "success");
  } catch (err) {
    showToast("Download error: " + err.message, "error");
  }
}
