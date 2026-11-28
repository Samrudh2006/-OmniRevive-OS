// ==============================================================================
// AWS CEDAR ZERO-TRUST AUTHORIZATION POLICIES (Official Cedar Compiler Validated)
// Target: OmniRevive-OS Banking SRE, Fast-Loop Recovery, & B2B Engine
// Specification: Cedar Policy Language (Executed via official Rust cedarpy)
// ==============================================================================

// POLICY 0 (policy0 -> policy_tenant_isolation_forbid):
// Global Cross-Tenant Isolation Guard
forbid (
    principal,
    action,
    resource
)
when {
    context has merchant_id &&
    context has resource_tenant_id &&
    context.merchant_id != context.resource_tenant_id
};

// POLICY 1 (policy1 -> policy_sre_circuit_breaker_permit):
// SRE Admin Authorization for Banking Switch Circuit Breaker Overrides
permit (
    principal == Role::"SRE_Admin",
    action in [Action::"TripCircuitBreaker", Action::"ResetCircuitBreaker"],
    resource is BankingSwitch
)
when {
    context.mfa_verified == true &&
    context.system_risk_score <= 85
};

// POLICY 2 (policy2 -> policy_b2b_gstin_mutation_permit):
// B2B Voice Agent & Finance Officer GSTIN Tax Invoice Mutation / PTP Policy
permit (
    principal,
    action in [Action::"MutateInvoiceGSTIN", Action::"ApprovePTP"],
    resource is B2BInvoice
)
when {
    (principal == Role::"Finance_Officer" || principal == Agent::"BedrockVoiceAgent" || principal == Role::"SRE_Admin") &&
    context.invoice_amount <= 500000 &&
    context.gstin_valid == true &&
    context.regulatory_compliance == "GST_RULE_46"
};

// POLICY 3 (policy3 -> policy_voice_turn_dispatch_permit):
// Autonomous Voice Turn Execution & Tax Email Dispatch
permit (
    principal,
    action in [Action::"ExecuteVoiceDialogueTurn", Action::"DispatchTaxInvoiceEmail"],
    resource is B2BInvoice
)
when {
    principal == Agent::"BedrockVoiceAgent" ||
    principal == Role::"SRE_Admin" ||
    principal == Role::"Finance_Officer"
};

// POLICY 4 (policy4 -> policy_audit_immutability_forbid):
// Universal Immutability Guard for Recovery Audit Trail
forbid (
    principal,
    action in [Action::"DeleteAuditRecord", Action::"TruncateAuditLog"],
    resource is AuditLog
);

// POLICY 5 (policy5 -> policy_fastloop_recovery_permit):
// Fast-Loop Recovery Engine Mandate & Payment Link Execution Policy
permit (
    principal,
    action in [Action::"ExecuteMandateRecovery", Action::"DispatchRecoveryLink"],
    resource is RecoveryWorkflow
)
when {
    (principal == Agent::"FastLoopRecoveryEngine" || principal == Role::"SRE_Admin" || principal == Role::"RecoveryWorker") &&
    context.amount_inr <= 500000 &&
    context.cedar_kill_switch == false &&
    (!(action == Action::"DispatchRecoveryLink") || context.quiet_hours_blocked == false)
};

// POLICY 6 (policy6 -> policy_cfo_approval_permit):
// Executive CFO Escalation Approval / Rejection Policy
permit (
    principal,
    action in [Action::"ApproveCFOEscalation", Action::"RejectCFOEscalation"],
    resource
)
when {
    (resource is CFOApproval || resource is CFOEscalation) &&
    (principal == Role::"CFO" || principal == Role::"SRE_Admin" || principal == Role::"Executive_Approver")
};
