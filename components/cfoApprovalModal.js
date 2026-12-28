/**
 * OmniRevive-OS CFO Executive Approval Component
 * Provides UI rendering, approval/rejection actions, and pending badge updates.
 */

import { fetchCFOQueue, approveCFOItem, rejectCFOItem, hasCfoAccessKey, setCfoAccessKey } from "../services/cfoService.js?v=0a0e15c384";
const fetchCfoQueue = fetchCFOQueue;
const approveEscalation = approveCFOItem;
const rejectEscalation = rejectCFOItem;
import { formatINR } from "../utils/formatters.js?v=896256e05d";
import { showToast } from "../utils/toast.js?v=1315572934";
import { escapeHtml } from "../utils/escapeHtml.js?v=82a69e794b";

let queueRequestVersion = 0;
export function initCfoAccessForm() {
  const form = document.getElementById("cfo-access-form");
  if (!form || form.dataset.connected) return;
  form.dataset.connected = "true";
  const field = document.getElementById("cfo-access-key");
  form.addEventListener("submit", event => {
    event.preventDefault();
    setCfoAccessKey(field.value.trim());
    field.value = "";
    void refreshCfoQueueUI();
  });
  document.getElementById("cfo-lock-btn").addEventListener("click", () => {
    setCfoAccessKey("");
    void refreshCfoQueueUI();
    field.focus();
  });
}

export async function refreshCfoQueueUI() {
  const container = document.getElementById("cfo-queue-tbody");
  const badgeEl = document.getElementById("cfo-pending-badge");
  const countEl = document.getElementById("cfo-pending-count");

  const state = document.getElementById("cfo-access-status");
  const currentVersion = ++queueRequestVersion;
  if (!container) return;
  if (!hasCfoAccessKey()) {
    container.replaceChildren();
    if (state) state.textContent = "Enter your CFO key to view the queue.";
    if (badgeEl) badgeEl.classList.add("hidden");
    if (countEl) countEl.textContent = ", ";
    return;
  }
  container.replaceChildren();
  if (state) state.textContent = "Checking CFO access…";
  try {
    const rawQueue = await fetchCfoQueue("PENDING_APPROVAL");
    if (currentVersion !== queueRequestVersion) return;
    if (state) state.textContent = "CFO queue unlocked.";
    const queue = Array.isArray(rawQueue) ? rawQueue : (rawQueue && Array.isArray(rawQueue.queue) ? rawQueue.queue : []);
    
    if (badgeEl) {
      if (queue.length > 0) {
        badgeEl.textContent = queue.length;
        badgeEl.classList.remove("hidden");
      } else {
        badgeEl.classList.add("hidden");
      }
    }
    if (countEl) {
      countEl.textContent = queue.length;
    }

    if (!container) return;

    if (queue.length === 0) {
      container.innerHTML = `
        <tr>
          <td colspan="7" class="py-8 text-center text-slate-500 font-mono text-xs">
            No pending CFO escalations in queue.
          </td>
        </tr>
      `;
      return;
    }

    container.innerHTML = queue.map((item) => {
      const recId = item.approval_id || item.escalation_id || "cfo_unknown";
      const targetEntity = item.entity_id || item.invoice_id || ", ";
      const safeId = escapeHtml(recId);
      const safeEntity = escapeHtml(targetEntity);
      const safeReason = escapeHtml(item.reason || "High-value escalation");
      const riskLevel = item.risk_level || (item.amount >= 100000 ? "CRITICAL" : "HIGH");
      return `
      <tr class="border-b border-slate-800/60 hover:bg-slate-800/30 transition text-xs font-mono">
        <td class="py-3 px-3 text-sky-400 font-semibold">${safeId}</td>
        <td class="py-3 px-3 text-slate-300">${safeEntity}</td>
        <td class="py-3 px-3 text-amber-300 font-semibold">${formatINR(item.amount)}</td>
        <td class="py-3 px-3 text-rose-400">-${formatINR(item.margin_loss || 0)}</td>
        <td class="py-3 px-3 text-slate-300 max-w-[200px] truncate" title="${safeReason}">${safeReason}</td>
        <td class="py-3 px-3">
          <span class="px-2 py-0.5 rounded text-[10px] font-bold ${
            riskLevel === 'CRITICAL' 
              ? 'bg-rose-950 text-rose-300 border border-rose-600/60' 
              : 'bg-amber-950 text-amber-300 border border-amber-600/60'
          }">
            ${escapeHtml(riskLevel)}
          </span>
        </td>
        <td class="py-3 px-3 flex items-center gap-2">
          <button data-inline="dyn" data-fn="handleCfoApprove" data-a1="${safeId}" class="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white text-[11px] font-sans font-semibold transition flex items-center gap-1 shadow-sm">
            <span>✓</span> Approve
          </button>
          <button data-inline="dyn" data-fn="handleCfoReject" data-a1="${safeId}" class="px-2.5 py-1 rounded bg-rose-900/80 hover:bg-rose-800 text-rose-200 text-[11px] font-sans font-semibold transition flex items-center gap-1 border border-rose-700/60">
            <span>✕</span> Reject
          </button>
        </td>
      </tr>
    `;
    }).join("");
  } catch (err) {
    if (currentVersion !== queueRequestVersion) return;
    setCfoAccessKey("");
    if (state) state.textContent = err.message;
    if (container) {
      container.innerHTML = `
        <tr>
          <td colspan="7" class="py-4 text-center text-rose-400 font-mono text-xs">
            Failed to load CFO queue: ${escapeHtml(err.message)}
          </td>
        </tr>
      `;
    }
  }
}

export async function handleCfoApprove(escalationId) {
  try {
    const res = await approveEscalation(escalationId, "Approved via CFO Executive Cockpit");
    showToast(`✓ Escalation ${escalationId} APPROVED by CFO! Audit block chained.`, "success");
    await refreshCfoQueueUI();
  } catch (err) {
    showToast(`Approval failed: ${err.message}`, "error");
  }
}

export async function handleCfoReject(escalationId) {
  try {
    const res = await rejectEscalation(escalationId, "Rejected via CFO Executive Cockpit");
    showToast(`Escalation ${escalationId} REJECTED. Dunning stopped.`, "warning");
    await refreshCfoQueueUI();
  } catch (err) {
    showToast(`Rejection failed: ${err.message}`, "error");
  }
}
