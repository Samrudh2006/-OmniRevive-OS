/**
 * OmniRevive-OS AWS Cloud & Cedar Zero-Trust Security Modal Component
 */

import { safeApiCall } from "../services/apiClient.js?v=d541dc2bb5";

export async function openAwsCedarModal() {
  const modal = document.getElementById("aws-cedar-modal");
  if (modal) {
    modal.classList.remove("hidden");
    modal.classList.add("flex");
    document.body.style.overflow = "hidden";

    // Emil Kowalski Modal Kinematics: Scale 0.96 -> 1, opacity 0 -> 1 with --ease-out
    modal.style.transition = "opacity 220ms cubic-bezier(0.23, 1, 0.32, 1)";
    modal.style.opacity = "0";

    const dialogBox = modal.querySelector("div");
    if (dialogBox) {
      dialogBox.style.transformOrigin = "center center";
      dialogBox.style.transition = "transform 240ms cubic-bezier(0.23, 1, 0.32, 1), opacity 220ms cubic-bezier(0.23, 1, 0.32, 1)";
      dialogBox.style.transform = "scale(0.96)";
      dialogBox.style.opacity = "0";
    }

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        modal.style.opacity = "1";
        if (dialogBox) {
          dialogBox.style.transform = "scale(1)";
          dialogBox.style.opacity = "1";
        }
      });
    });
  }

  // Fetch live Bedrock status
  try {
    const resp = await safeApiCall("https://omnirevive-os.onrender.com/aws/bedrock/status");
    const bd = resp?.data || resp;
    if (bd && bd.foundation_model) {
      const mEl = document.getElementById("aws-modal-model");
      if (mEl) mEl.innerText = bd.foundation_model.split("-").slice(0, 3).join(" ") || "Claude 3.5 Sonnet";
    }
  } catch (e) {
    console.warn("Bedrock status fetch failed", e);
  }

  // Fetch live Cedar policies
  try {
    const resp = await safeApiCall("https://omnirevive-os.onrender.com/aws/cedar/policies");
    const pol = resp?.data || resp;
    if (pol && pol.policy_sha256) {
      const hEl = document.getElementById("aws-modal-hash");
      if (hEl) hEl.innerText = `SHA: ${pol.policy_sha256.substring(0, 16)}...`;
      const pEl = document.getElementById("aws-modal-policy-text");
      if (pEl && pol.raw_policies) pEl.innerText = pol.raw_policies;
    }
  } catch (e) {
    console.warn("Cedar policies fetch failed", e);
  }
}

export function closeAwsCedarModal() {
  const modal = document.getElementById("aws-cedar-modal");
  if (modal) {
    const dialogBox = modal.querySelector("div");
    modal.style.transition = "opacity 180ms cubic-bezier(0.23, 1, 0.32, 1)";
    modal.style.opacity = "0";
    if (dialogBox) {
      dialogBox.style.transition = "transform 180ms cubic-bezier(0.23, 1, 0.32, 1), opacity 160ms cubic-bezier(0.23, 1, 0.32, 1)";
      dialogBox.style.transform = "scale(0.97)";
      dialogBox.style.opacity = "0";
    }

    setTimeout(() => {
      modal.classList.add("hidden");
      modal.classList.remove("flex");
      document.body.style.overflow = "auto";
    }, 190);
  }
}

export function applyCedarTestCase(val) {
  const principalInput = document.getElementById("cedar-input-principal");
  const actionInput = document.getElementById("cedar-input-action");
  const resourceInput = document.getElementById("cedar-input-resource");
  const mfaSelect = document.getElementById("cedar-input-mfa");

  if (val === "sre_allow") {
    if (principalInput) principalInput.value = "Role::SRE_Admin";
    if (actionInput) actionInput.value = "Action::TripCircuitBreaker";
    if (resourceInput) resourceInput.value = "BankingSwitch::SBI";
    if (mfaSelect) mfaSelect.value = "true";
  } else if (val === "dev_deny") {
    if (principalInput) principalInput.value = "Role::Junior_Dev";
    if (actionInput) actionInput.value = "Action::TripCircuitBreaker";
    if (resourceInput) resourceInput.value = "BankingSwitch::SBI";
    if (mfaSelect) mfaSelect.value = "false";
  } else if (val === "gstin_allow") {
    if (principalInput) principalInput.value = "Agent::BedrockVoiceAgent";
    if (actionInput) actionInput.value = "Action::MutateInvoiceGSTIN";
    if (resourceInput) resourceInput.value = "B2BInvoice::inv_enterprise_998";
    if (mfaSelect) mfaSelect.value = "true";
  } else if (val === "audit_forbid") {
    if (principalInput) principalInput.value = "Role::SuperAdmin";
    if (actionInput) actionInput.value = "Action::DeleteAuditRecord";
    if (resourceInput) resourceInput.value = "AuditLog::recovery_audit";
    if (mfaSelect) mfaSelect.value = "true";
  }
  runCedarTestEvaluation();
}

export async function runCedarTestEvaluation() {
  const principal = document.getElementById("cedar-input-principal")?.value || "Role::SRE_Admin";
  const action = document.getElementById("cedar-input-action")?.value || "Action::TripCircuitBreaker";
  const resource = document.getElementById("cedar-input-resource")?.value || "BankingSwitch::SBI";
  const mfa = document.getElementById("cedar-input-mfa")?.value === "true";

  const badge = document.getElementById("cedar-result-badge");
  const details = document.getElementById("cedar-result-details");
  if (badge) {
    badge.innerText = "EVALUATING...";
    badge.className = "px-2.5 py-0.5 rounded text-[11px] font-extrabold bg-amber-500/20 text-amber-500 border border-amber-500/40 animate-pulse";
  }

  try {
    const resp = await safeApiCall("https://omnirevive-os.onrender.com/aws/cedar/evaluate", "POST", {
      principal,
      action,
      resource,
      context: { mfa_verified: mfa, system_risk_score: 35, proposed_gstin: "29AABCU9603R1Z2", invoice_amount: 125000, regulatory_compliance: "GST_RULE_46" }
    });

    const d = resp?.data || resp;
    const voiceVerdict = document.getElementById("voice-bar-cedar-verdict");
    if (voiceVerdict && d && d.decision) {
      voiceVerdict.textContent = d.decision;
      voiceVerdict.className = `px-1 py-0.2 text-[9px] rounded font-bold ${d.decision === "ALLOW"
        ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"}`;
    }
    if (d && d.decision) {
      if (badge) {
        if (d.decision === "ALLOW") {
          badge.innerText = "ALLOW";
          badge.className = "px-2.5 py-0.5 rounded text-[11px] font-extrabold cedar-badge-allow shadow-sm";
        } else {
          badge.innerText = "DENY";
          badge.className = "px-2.5 py-0.5 rounded text-[11px] font-extrabold cedar-badge-deny shadow-sm";
        }
      }
      if (details) {
        details.innerText = `Policy: ${d.policy_id} • ${d.diagnostics?.reason || "Verified Cedar evaluation"}`;
      }
    }
  } catch (err) {
    if (badge) {
      badge.innerText = "ERROR";
      badge.className = "px-2.5 py-0.5 rounded text-[11px] font-extrabold cedar-badge-deny shadow-sm";
    }
    if (details) details.innerText = "Evaluation call failed: " + err.message;
  }
}
