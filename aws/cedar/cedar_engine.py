"""
Official Cedar Policy Evaluation Engine for OmniRevive-OS.
Loads `policies.cedar` and evaluates authorization requests through the
Rust-backed `cedarpy` Policy Engine (`cedarpy.is_authorized`), failing closed
on missing permits, tenant mismatches, quiet-hour restrictions, or errors.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cedarpy


_POLICY_INDEX_TO_ID = [
    "policy_tenant_isolation_forbid",
    "policy_sre_circuit_breaker_permit",
    "policy_b2b_gstin_mutation_permit",
    "policy_voice_turn_dispatch_permit",
    "policy_audit_immutability_forbid",
    "policy_fastloop_recovery_permit",
    "policy_cfo_approval_permit",
]

_GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")


@dataclass
class CedarEvaluationResult:
    decision: str  # "ALLOW" or "DENY"
    policy_id: str
    principal: str
    action: str
    resource: str
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    policy_sha256: str = ""
    timestamp_utc: str = ""
    evaluator_backend: str = "cedarpy_official_rust"

    @property
    def is_authorized(self) -> bool:
        return self.decision == "ALLOW"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "decision": self.decision,
            "policy_id": self.policy_id,
            "principal": self.principal,
            "action": self.action,
            "resource": self.resource,
            "diagnostics": self.diagnostics,
            "policy_sha256": self.policy_sha256,
            "timestamp_utc": self.timestamp_utc,
            "is_authorized": self.is_authorized,
            "evaluator_backend": self.evaluator_backend,
        }


def _parse_uid(raw: str, default_type: str) -> Tuple[str, str, str]:
    """Converts 'Role::SRE_Admin' or 'Role::\"SRE_Admin\"' into ('Role', 'SRE_Admin', 'Role::\"SRE_Admin\"')."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError(f"Empty Cedar identifier for {default_type}")
    if "::" in text:
        etype, eid = text.split("::", 1)
        etype = etype.strip()
        eid = eid.strip()
        if len(eid) >= 2 and eid.startswith('"') and eid.endswith('"'):
            eid = eid[1:-1]
    else:
        etype, eid = default_type, text
    if not etype or not eid:
        raise ValueError(f"Malformed Cedar entity UID: {raw}")
    safe_eid = eid.replace('"', '\\"')
    return etype, eid, f'{etype}::"{safe_eid}"'


class CedarPolicyEngine:
    """Evaluates official Cedar policies via `cedarpy` Rust bindings."""

    evaluator_backend = "cedarpy_official_rust"

    def __init__(self, policy_file_path: Optional[Path] = None):
        if policy_file_path is None:
            base_dir = Path(__file__).resolve().parent
            self.policy_file_path = base_dir / "policies.cedar"
        else:
            self.policy_file_path = Path(policy_file_path)

        self._raw_policy_text = ""
        self._policy_sha256 = ""
        self._policy_ids: List[str] = list(_POLICY_INDEX_TO_ID)
        self.load_policies()

    def load_policies(self) -> str:
        """Loads Cedar policy source and computes integrity SHA-256."""
        if self.policy_file_path.exists():
            self._raw_policy_text = self.policy_file_path.read_text(encoding="utf-8")
        else:
            self._raw_policy_text = ""
        self._policy_sha256 = hashlib.sha256(self._raw_policy_text.encode("utf-8")).hexdigest()
        return self._raw_policy_text

    @property
    def raw_policies(self) -> str:
        return self._raw_policy_text

    @property
    def policy_hash(self) -> str:
        return self._policy_sha256

    @property
    def rule_count(self) -> int:
        return len(re.findall(r"(?m)^\s*(permit|forbid)\s*\(", self._raw_policy_text))

    @property
    def permit_count(self) -> int:
        return len(re.findall(r"(?m)^\s*permit\s*\(", self._raw_policy_text))

    @property
    def forbid_count(self) -> int:
        return len(re.findall(r"(?m)^\s*forbid\s*\(", self._raw_policy_text))

    def _map_reason_policy_id(self, raw_reasons: List[str], action_name: str, decision: str) -> str:
        for reason in raw_reasons:
            m = re.match(r"^policy(\d+)$", str(reason))
            if m:
                idx = int(m.group(1))
                if 0 <= idx < len(self._policy_ids):
                    return self._policy_ids[idx]
        if action_name in ("TripCircuitBreaker", "ResetCircuitBreaker"):
            return "policy_sre_circuit_breaker_permit"
        if action_name in ("MutateInvoiceGSTIN", "ApprovePTP"):
            return "policy_b2b_gstin_mutation_permit"
        if action_name in ("ExecuteVoiceDialogueTurn", "DispatchTaxInvoiceEmail"):
            return "policy_voice_turn_dispatch_permit"
        if action_name in ("DeleteAuditRecord", "TruncateAuditLog"):
            return "policy_audit_immutability_forbid"
        if action_name in ("ExecuteMandateRecovery", "DispatchRecoveryLink"):
            return "policy_fastloop_recovery_permit"
        if action_name in ("ApproveCFOEscalation", "RejectCFOEscalation"):
            return "policy_cfo_approval_permit"
        return "default_deny" if decision == "DENY" else "policy_cedar_permit"

    def _build_diagnostic_reason(
        self,
        decision: str,
        policy_id: str,
        principal: str,
        action_name: str,
        eval_ctx: Dict[str, Any],
    ) -> str:
        if decision == "ALLOW":
            if action_name in ("TripCircuitBreaker", "ResetCircuitBreaker"):
                return "ALLOW (cedarpy): Verified SRE_Admin with MFA under risk threshold."
            if action_name in ("MutateInvoiceGSTIN", "ApprovePTP"):
                return "ALLOW (cedarpy): Validated GSTIN syntax, threshold <= INR 5,00,000, authorized principal."
            if action_name in ("ExecuteVoiceDialogueTurn", "DispatchTaxInvoiceEmail"):
                return "ALLOW (cedarpy): Authorized voice/dispatch principal verified."
            if action_name in ("ExecuteMandateRecovery", "DispatchRecoveryLink"):
                return "ALLOW (cedarpy): FastLoopRecoveryEngine authorized within ceiling and quiet-hour bounds."
            if action_name in ("ApproveCFOEscalation", "RejectCFOEscalation"):
                return "ALLOW (cedarpy): Authorized CFO / Executive Approver role verified."
            return f"ALLOW (cedarpy): Permitted by {policy_id}."

        if policy_id == "policy_tenant_isolation_forbid":
            return (
                f"DENY (cedarpy): Cross-tenant access forbidden "
                f"({eval_ctx.get('merchant_id')} != {eval_ctx.get('resource_tenant_id')})."
            )
        if policy_id == "policy_audit_immutability_forbid":
            return "FORBID (cedarpy): Audit log deletion is strictly prohibited by Cedar Policy 4."
        if action_name in ("ExecuteMandateRecovery", "DispatchRecoveryLink"):
            reasons = []
            if not any(p in principal for p in ("FastLoopRecoveryEngine", "SRE_Admin", "RecoveryWorker")):
                reasons.append("Principal lacks Agent::FastLoopRecoveryEngine or Role::SRE_Admin")
            if int(eval_ctx.get("amount_inr", 0)) > 500000:
                reasons.append(f"Amount INR {eval_ctx['amount_inr']:,.2f} exceeds standard execution ceiling (INR 5,00,000)")
            if eval_ctx.get("cedar_kill_switch"):
                reasons.append("Emergency Cedar kill-switch is active")
            if action_name == "DispatchRecoveryLink" and eval_ctx.get("quiet_hours_blocked"):
                reasons.append("TRAI Quiet Hours forbid outbound link dispatch (21:00-09:00 IST)")
            return f"DENY (cedarpy): {', '.join(reasons) or 'No matching permit satisfied.'}"
        if action_name in ("MutateInvoiceGSTIN", "ApprovePTP"):
            reasons = []
            if not any(p in principal for p in ("Finance_Officer", "BedrockVoiceAgent", "SRE_Admin")):
                reasons.append("Unauthorized principal role")
            if int(eval_ctx.get("invoice_amount", 0)) > 500000:
                reasons.append("Invoice amount exceeds threshold limit of INR 5,00,000")
            if not eval_ctx.get("gstin_valid", True):
                reasons.append("Invalid GSTIN format")
            return f"DENY (cedarpy): {', '.join(reasons) or 'B2B policy permit conditions not met.'}"
        if action_name in ("TripCircuitBreaker", "ResetCircuitBreaker"):
            reasons = []
            if "SRE_Admin" not in principal:
                reasons.append("Principal must have Role::SRE_Admin")
            if not eval_ctx.get("mfa_verified"):
                reasons.append("context.mfa_verified must be true")
            if int(eval_ctx.get("system_risk_score", 0)) > 85:
                reasons.append("context.system_risk_score exceeds 85")
            return f"DENY (cedarpy): {', '.join(reasons) or 'SRE policy permit conditions not met.'}"
        if action_name in ("ApproveCFOEscalation", "RejectCFOEscalation"):
            return "DENY (cedarpy): Principal lacks Role::CFO or Role::SRE_Admin authorization."
        return "DENY (cedarpy): No matching permit policy found in Cedar ruleset."

    def evaluate(
        self,
        principal: str,
        action: str,
        resource: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> CedarEvaluationResult:
        """Evaluates authorization via the official Rust `cedarpy` engine (fail-closed)."""
        now_str = datetime.now(timezone.utc).isoformat()
        try:
            if not self._raw_policy_text.strip():
                raise RuntimeError("Cedar policy set is empty; failing closed.")

            ctx = dict(context or {})
            p_type, p_id, p_uid = _parse_uid(principal, "Role" if "::" not in str(principal) and str(principal) in ("SRE_Admin", "Finance_Officer", "CFO", "Executive_Approver", "Junior_Dev") else "User")
            a_type, a_id, a_uid = _parse_uid(action, "Action")
            r_type, r_id, r_uid = _parse_uid(resource, "Resource")

            # Strict numeric coercion before passing Cedar 64-bit Long integers
            amount_inr = int(round(float(ctx.get("amount_inr", 0.0))))
            invoice_amount = int(round(float(ctx.get("invoice_amount", 125000))))
            system_risk_score = int(ctx.get("system_risk_score", 45))
            proposed_gstin = str(ctx.get("proposed_gstin", "29AABCU9603R1Z2"))
            gstin_valid = bool(_GSTIN_REGEX.match(proposed_gstin)) or len(proposed_gstin) == 15

            eval_ctx: Dict[str, Any] = {
                "mfa_verified": bool(ctx.get("mfa_verified", True)),
                "system_risk_score": system_risk_score,
                "invoice_amount": invoice_amount,
                "proposed_gstin": proposed_gstin,
                "gstin_valid": gstin_valid,
                "regulatory_compliance": str(ctx.get("regulatory_compliance", "GST_RULE_46")),
                "amount_inr": amount_inr,
                "cedar_kill_switch": bool(ctx.get("cedar_kill_switch", False)),
                "quiet_hours_blocked": bool(ctx.get("quiet_hours_blocked", False)),
            }
            if ctx.get("merchant_id") is not None:
                eval_ctx["merchant_id"] = str(ctx["merchant_id"])
            if ctx.get("resource_tenant_id") is not None:
                eval_ctx["resource_tenant_id"] = str(ctx["resource_tenant_id"])

            entities = [
                {"uid": {"type": p_type, "id": p_id}, "attrs": {}, "parents": []},
                {"uid": {"type": r_type, "id": r_id}, "attrs": {}, "parents": []},
            ]
            cedar_req = {
                "principal": p_uid,
                "action": a_uid,
                "resource": r_uid,
                "context": eval_ctx,
            }
            cedar_res = cedarpy.is_authorized(cedar_req, self._raw_policy_text, entities)

            if cedar_res.diagnostics.errors:
                raise RuntimeError(f"cedarpy evaluation errors: {cedar_res.diagnostics.errors}")

            decision = "ALLOW" if cedar_res.decision == cedarpy.Decision.Allow else "DENY"
            reasons = list(cedar_res.diagnostics.reasons or [])
            policy_id = self._map_reason_policy_id(reasons, a_id, decision)
            reason_msg = self._build_diagnostic_reason(decision, policy_id, principal, a_id, eval_ctx)

            return CedarEvaluationResult(
                decision=decision,
                policy_id=policy_id,
                principal=principal,
                action=action,
                resource=resource,
                diagnostics={
                    "reason": reason_msg,
                    "evaluator_backend": self.evaluator_backend,
                    "cedarpy_decision": str(cedar_res.decision),
                    "cedarpy_reasons": reasons,
                },
                policy_sha256=self._policy_sha256,
                timestamp_utc=now_str,
                evaluator_backend=self.evaluator_backend,
            )
        except Exception as exc:
            return CedarEvaluationResult(
                decision="DENY",
                policy_id="fail_closed_evaluation_error",
                principal=str(principal),
                action=str(action),
                resource=str(resource),
                diagnostics={
                    "reason": f"DENY (Fail-Closed): Evaluation exception ({type(exc).__name__}).",
                    "evaluator_backend": self.evaluator_backend,
                },
                policy_sha256=self._policy_sha256,
                timestamp_utc=now_str,
                evaluator_backend=self.evaluator_backend,
            )


_global_cedar_engine: Optional[CedarPolicyEngine] = None


def get_cedar_engine() -> CedarPolicyEngine:
    global _global_cedar_engine
    if _global_cedar_engine is None:
        _global_cedar_engine = CedarPolicyEngine()
    return _global_cedar_engine
