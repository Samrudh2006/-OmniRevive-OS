"""
OmniRevive-OS :: Phase 3 Executable On-Device WASM POS Diagnostic Kernel
=======================================================================
Pure-Python WebAssembly v1 (MVP) binary assembler and metadata registry for
deterministic, offline-capable Point-of-Sale (POS) payment recovery diagnostics.

Zero external dependencies: emits standard WASM v1 bytecode (``\\x00asm\\x01\\x00\\x00\\x00``)
using real i32 WebAssembly VM instructions (locals, comparisons, bitwise ops,
nested ``if/else``, ``call``, ``return``, arithmetic, and bit-shifts) within a
strict <16 KB binary budget.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Dict, List, Optional, Tuple

WASM_MAGIC_VERSION = b"\x00asm\x01\x00\x00\x00"
WASM_POS_KERNEL_NAME = "OmniRevive-WASM-POS-DiagnosticKernel"
WASM_POS_KERNEL_VERSION = "3.0.0"
WASM_POS_BINARY_BUDGET_BYTES = 16384  # Strict < 16 KB edge POS budget

MAX_RETRY_ATTEMPTS = 3
HIGH_VALUE_THRESHOLD_PAISE = 5_000_000  # INR 50,000.00 (matches config.HIGH_VALUE_THRESHOLD_INR)
TRAI_QUIET_START_HOUR_IST = 21          # 21:00 IST (9:00 PM)
TRAI_QUIET_END_HOUR_IST = 9             # 09:00 IST (9:00 AM)

# ---------------------------------------------------------------------------
# Deterministic Diagnostic Semantics Constants
# ---------------------------------------------------------------------------
ERROR_CLASS_UNKNOWN = 0
ERROR_CLASS_TRANSIENT_GATEWAY = 1
ERROR_CLASS_INSUFFICIENT_FUNDS = 2
ERROR_CLASS_EXPIRED_MANDATE = 3
ERROR_CLASS_ABANDONED_AUTH = 4
ERROR_CLASS_SUSPICIOUS_VELOCITY = 5

ERROR_CLASSES: Dict[int, Dict[str, Any]] = {
    ERROR_CLASS_UNKNOWN: {
        "name": "UNKNOWN",
        "description": "Unrecognized or out-of-catalog error code.",
        "code_ranges": [],
        "alias_codes": [],
    },
    ERROR_CLASS_TRANSIENT_GATEWAY: {
        "name": "TRANSIENT_GATEWAY",
        "description": "Transient bank switch, NPCI U30, or gateway timeout degradation.",
        "code_ranges": [[100, 199]],
        "alias_codes": [91, 408, 429, 500, 502, 503, 504],
    },
    ERROR_CLASS_INSUFFICIENT_FUNDS: {
        "name": "INSUFFICIENT_FUNDS",
        "description": "Soft balance decline or daily UPI transaction limit exceeded.",
        "code_ranges": [[200, 299]],
        "alias_codes": [51, 61],
    },
    ERROR_CLASS_EXPIRED_MANDATE: {
        "name": "EXPIRED_MANDATE",
        "description": "Expired card token, inactive e-mandate, or stale cryptogram.",
        "code_ranges": [[300, 399]],
        "alias_codes": [54],
    },
    ERROR_CLASS_ABANDONED_AUTH: {
        "name": "ABANDONED_AUTH",
        "description": "Customer abandoned 2FA/OTP step, invalid MPIN, or dismissed modal.",
        "code_ranges": [[400, 499]],  # 408 and 429 are routed to TRANSIENT_GATEWAY first
        "alias_codes": [55],
    },
    ERROR_CLASS_SUSPICIOUS_VELOCITY: {
        "name": "SUSPICIOUS_VELOCITY",
        "description": "Fraud risk, velocity spike, or security anomaly requiring immediate escalation.",
        "code_ranges": [[600, 699]],
        "alias_codes": [59, 63],
    },
}

DECISION_SUPPRESS_INVALID = 0
DECISION_DELAYED_RETRY = 1
DECISION_DISPATCH_PAYMENT_LINK = 2
DECISION_DEFER_TRAI_QUIET_HOURS = 3
DECISION_ESCALATE_HIGH_VALUE = 4
DECISION_ESCALATE_FRAUD = 5
DECISION_SUPPRESS_RETRY_EXHAUSTED = 6

DECISION_CODES: Dict[int, Dict[str, str]] = {
    DECISION_SUPPRESS_INVALID: {
        "name": "SUPPRESS_INVALID",
        "action": "SUPPRESS",
        "description": "Suppress due to non-positive amount, negative attempt count, or unknown error code.",
    },
    DECISION_DELAYED_RETRY: {
        "name": "DELAYED_RETRY",
        "action": "RETRY_SILENT_SWITCH",
        "description": "Transient switch/gateway degradation within retry budget; schedule silent retry via compute_backoff_seconds.",
    },
    DECISION_DISPATCH_PAYMENT_LINK: {
        "name": "DISPATCH_PAYMENT_LINK",
        "action": "DISPATCH_RECOVERY_LINK",
        "description": "Customer-recoverable decline during legal TRAI active hours (09:00-20:59 IST); send UPI/WhatsApp recovery link.",
    },
    DECISION_DEFER_TRAI_QUIET_HOURS: {
        "name": "DEFER_TRAI_QUIET_HOURS",
        "action": "DEFER_TO_0905_IST",
        "description": "Customer outreach blocked during TRAI quiet hours (21:00-08:59 IST); defer until 09:05 IST.",
    },
    DECISION_ESCALATE_HIGH_VALUE: {
        "name": "ESCALATE_HIGH_VALUE",
        "action": "CFO_DUAL_KEY_ESCALATION",
        "description": "Transaction exceeds INR 50,000 (5,000,000 paise); quarantine for CFO dual-key approval.",
    },
    DECISION_ESCALATE_FRAUD: {
        "name": "ESCALATE_FRAUD",
        "action": "SECURITY_OPS_ESCALATION",
        "description": "Suspicious velocity or security anomaly; halt automated recovery and escalate immediately.",
    },
    DECISION_SUPPRESS_RETRY_EXHAUSTED: {
        "name": "SUPPRESS_RETRY_EXHAUSTED",
        "action": "SUPPRESS_EXHAUSTED",
        "description": "Attempt count exceeds MAX_RETRY_ATTEMPTS (3); suppress further automated retries.",
    },
}

# Backoff formula for retryable classes (1..4) with attempt_count in [0..3]:
#   eff_attempt = 1 if attempt_count < 1 else attempt_count
#   shift = eff_attempt - 1
#   backoff_sec = base_sec * (1 << shift) + (shift * shift * quad_step_sec)
BACKOFF_PROFILES: Dict[int, Dict[str, Any]] = {
    ERROR_CLASS_UNKNOWN: {
        "class_name": "UNKNOWN",
        "base_sec": 0,
        "quad_step_sec": 0,
        "schedule_by_attempt": {"1": 0, "2": 0, "3": 0, "4": 0},
    },
    ERROR_CLASS_TRANSIENT_GATEWAY: {
        "class_name": "TRANSIENT_GATEWAY",
        "base_sec": 45,
        "quad_step_sec": 30,
        "schedule_by_attempt": {"1": 45, "2": 120, "3": 300, "4": 0},
    },
    ERROR_CLASS_INSUFFICIENT_FUNDS: {
        "class_name": "INSUFFICIENT_FUNDS",
        "base_sec": 300,
        "quad_step_sec": 300,
        "schedule_by_attempt": {"1": 300, "2": 900, "3": 2400, "4": 0},
    },
    ERROR_CLASS_EXPIRED_MANDATE: {
        "class_name": "EXPIRED_MANDATE",
        "base_sec": 120,
        "quad_step_sec": 60,
        "schedule_by_attempt": {"1": 120, "2": 300, "3": 720, "4": 0},
    },
    ERROR_CLASS_ABANDONED_AUTH: {
        "class_name": "ABANDONED_AUTH",
        "base_sec": 15,
        "quad_step_sec": 15,
        "schedule_by_attempt": {"1": 15, "2": 45, "3": 120, "4": 0},
    },
    ERROR_CLASS_SUSPICIOUS_VELOCITY: {
        "class_name": "SUSPICIOUS_VELOCITY",
        "base_sec": 0,
        "quad_step_sec": 0,
        "schedule_by_attempt": {"1": 0, "2": 0, "3": 0, "4": 0},
    },
}

CANONICAL_ERROR_CODE_EXAMPLES: Dict[str, int] = {
    "GATEWAY_ERROR": 100,
    "GATEWAY_TIMEOUT": 101,
    "UPI_U30_DEGRADATION": 102,
    "NPCI_SWITCH_DEGRADATION": 103,
    "HTTP_504_GATEWAY_TIMEOUT": 504,
    "ISO8583_SWITCH_INOPERATIVE": 91,
    "INSUFFICIENT_FUNDS": 200,
    "BALANCE_LOW": 201,
    "ISO8583_INSUFFICIENT_FUNDS": 51,
    "EXPIRED_MANDATE": 300,
    "TOKEN_REVOKED": 302,
    "ISO8583_EXPIRED_CARD": 54,
    "ABANDONED_AUTH": 400,
    "OTP_EXPIRED": 402,
    "ISO8583_INCORRECT_PIN": 55,
    "SUSPICIOUS_VELOCITY": 600,
    "HIGH_RISK_ANOMALY": 601,
    "ISO8583_SECURITY_VIOLATION": 63,
}

EXPORT_SPECS: List[Dict[str, Any]] = [
    {
        "name": "is_trai_quiet_hours",
        "params": [{"name": "hour_ist", "type": "i32"}],
        "results": ["i32"],
        "description": (
            "Returns 1 during TRAI quiet hours (hour_ist < 9 or hour_ist >= 21, failing closed on out-of-range hours) "
            "and 0 during active window (09..20 IST)."
        ),
    },
    {
        "name": "classify_error_class",
        "params": [{"name": "error_code", "type": "i32"}],
        "results": ["i32"],
        "description": (
            "Maps numeric POS/HTTP/ISO-8583 error code into deterministic FailureClass enum "
            "(0=UNKNOWN, 1=TRANSIENT_GATEWAY, 2=INSUFFICIENT_FUNDS, 3=EXPIRED_MANDATE, "
            "4=ABANDONED_AUTH, 5=SUSPICIOUS_VELOCITY)."
        ),
    },
    {
        "name": "compute_backoff_seconds",
        "params": [
            {"name": "error_code", "type": "i32"},
            {"name": "attempt_count", "type": "i32"},
        ],
        "results": ["i32"],
        "description": (
            "Computes deterministic retry delay in seconds using base * (1 << shift) + shift^2 * quad_step. "
            "Attempt 0 normalizes to 1; attempts > 3, negative attempts, UNKNOWN, and SUSPICIOUS_VELOCITY return 0."
        ),
    },
    {
        "name": "diagnose_recovery_code",
        "params": [
            {"name": "error_code", "type": "i32"},
            {"name": "attempt_count", "type": "i32"},
            {"name": "amount_paise", "type": "i32"},
            {"name": "hour_ist", "type": "i32"},
        ],
        "results": ["i32"],
        "description": (
            "Executes full deterministic POS recovery decision tree: validates bounds -> classifies error -> "
            "escalates fraud (5) -> suppresses exhausted retries >3 (6) -> escalates high-value >5,000,000 paise (4) -> "
            "routes transient switch failures to silent retry (1) or checks TRAI quiet hours for outreach (3 vs 2)."
        ),
    },
]


# ---------------------------------------------------------------------------
# Pure-Python WebAssembly v1 Binary Encoding Primitives
# ---------------------------------------------------------------------------
VALTYPE_I32 = 0x7F
BLOCKTYPE_VOID = 0x40
BLOCKTYPE_I32 = 0x7F
FUNC_TYPE_TAG = 0x60
EXPORT_KIND_FUNC = 0x00

OP_BLOCK = 0x02
OP_IF = 0x04
OP_ELSE = 0x05
OP_END = 0x0B
OP_RETURN = 0x0F
OP_CALL = 0x10
OP_LOCAL_GET = 0x20
OP_LOCAL_SET = 0x21
OP_LOCAL_TEE = 0x22
OP_I32_CONST = 0x41
OP_I32_EQZ = 0x45
OP_I32_EQ = 0x46
OP_I32_NE = 0x47
OP_I32_LT_S = 0x48
OP_I32_GT_S = 0x4A
OP_I32_LE_S = 0x4C
OP_I32_GE_S = 0x4E
OP_I32_ADD = 0x6A
OP_I32_SUB = 0x6B
OP_I32_MUL = 0x6C
OP_I32_AND = 0x71
OP_I32_OR = 0x72
OP_I32_SHL = 0x74


def encode_u32_leb128(value: int) -> bytes:
    """Encode a non-negative integer as unsigned LEB128."""
    if value < 0:
        raise ValueError(f"Unsigned LEB128 requires non-negative value, got {value}")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value != 0:
            byte |= 0x80
        out.append(byte)
        if value == 0:
            break
    return bytes(out)


def encode_s32_leb128(value: int) -> bytes:
    """Encode a signed 32-bit integer as signed LEB128 for i32.const immediates."""
    if value < -0x80000000 or value > 0x7FFFFFFF:
        raise ValueError(f"Signed 32-bit integer out of range: {value}")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        done = (value == 0 and (byte & 0x40) == 0) or (value == -1 and (byte & 0x40) != 0)
        if not done:
            byte |= 0x80
        out.append(byte)
        if done:
            break
    return bytes(out)


def _encode_section(section_id: int, payload: bytes) -> bytes:
    return bytes([section_id]) + encode_u32_leb128(len(payload)) + payload


def _encode_vector(items: List[bytes]) -> bytes:
    return encode_u32_leb128(len(items)) + b"".join(items)


class WasmCodeBuilder:
    """Composable WASM instruction stream builder for i32 function bodies."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def op(self, opcode: int) -> "WasmCodeBuilder":
        self.buf.append(opcode)
        return self

    def i32_const(self, value: int) -> "WasmCodeBuilder":
        self.buf.append(OP_I32_CONST)
        self.buf.extend(encode_s32_leb128(value))
        return self

    def local_get(self, idx: int) -> "WasmCodeBuilder":
        self.buf.append(OP_LOCAL_GET)
        self.buf.extend(encode_u32_leb128(idx))
        return self

    def local_set(self, idx: int) -> "WasmCodeBuilder":
        self.buf.append(OP_LOCAL_SET)
        self.buf.extend(encode_u32_leb128(idx))
        return self

    def local_tee(self, idx: int) -> "WasmCodeBuilder":
        self.buf.append(OP_LOCAL_TEE)
        self.buf.extend(encode_u32_leb128(idx))
        return self

    def call(self, func_idx: int) -> "WasmCodeBuilder":
        self.buf.append(OP_CALL)
        self.buf.extend(encode_u32_leb128(func_idx))
        return self

    def if_block(self, block_type: int = BLOCKTYPE_VOID) -> "WasmCodeBuilder":
        self.buf.append(OP_IF)
        self.buf.append(block_type)
        return self

    def else_block(self) -> "WasmCodeBuilder":
        self.buf.append(OP_ELSE)
        return self

    def end(self) -> "WasmCodeBuilder":
        self.buf.append(OP_END)
        return self

    def ret(self) -> "WasmCodeBuilder":
        self.buf.append(OP_RETURN)
        return self

    def emit_eq_const(self, local_idx: int, value: int) -> "WasmCodeBuilder":
        return self.local_get(local_idx).i32_const(value).op(OP_I32_EQ)

    def emit_in_range(self, local_idx: int, low: int, high: int) -> "WasmCodeBuilder":
        self.local_get(local_idx).i32_const(low).op(OP_I32_GE_S)
        self.local_get(local_idx).i32_const(high).op(OP_I32_LE_S)
        return self.op(OP_I32_AND)

    def emit_or_predicates(self, predicates: List[Callable[["WasmCodeBuilder"], None]]) -> "WasmCodeBuilder":
        for idx, pred in enumerate(predicates):
            pred(self)
            if idx > 0:
                self.op(OP_I32_OR)
        return self

    def build_body(self, extra_i32_locals: int = 0) -> bytes:
        if extra_i32_locals > 0:
            locals_hdr = encode_u32_leb128(1) + encode_u32_leb128(extra_i32_locals) + bytes([VALTYPE_I32])
        else:
            locals_hdr = b"\x00"
        body = locals_hdr + bytes(self.buf) + bytes([OP_END])
        return encode_u32_leb128(len(body)) + body


# ---------------------------------------------------------------------------
# Module Assembly: 4 Real Executable WASM Functions
# ---------------------------------------------------------------------------
FUNC_IDX_IS_TRAI_QUIET_HOURS = 0
FUNC_IDX_CLASSIFY_ERROR_CLASS = 1
FUNC_IDX_COMPUTE_BACKOFF_SECONDS = 2
FUNC_IDX_DIAGNOSE_RECOVERY_CODE = 3


def _build_is_trai_quiet_hours_body() -> bytes:
    """Func 0: is_trai_quiet_hours(hour_ist: i32) -> i32."""
    w = WasmCodeBuilder()
    # Quiet hours: hour_ist < 9 || hour_ist >= 21 (fails closed for <0 or >23)
    w.local_get(0).i32_const(TRAI_QUIET_END_HOUR_IST).op(OP_I32_LT_S)
    w.local_get(0).i32_const(TRAI_QUIET_START_HOUR_IST).op(OP_I32_GE_S)
    w.op(OP_I32_OR)
    w.if_block(BLOCKTYPE_I32)
    w.i32_const(1)
    w.else_block()
    w.i32_const(0)
    w.end()
    return w.build_body(extra_i32_locals=0)


def _build_classify_error_class_body() -> bytes:
    """Func 1: classify_error_class(error_code: i32) -> i32."""
    w = WasmCodeBuilder()
    # Local 1 stores classified error class
    branches: List[Tuple[int, List[Callable[[WasmCodeBuilder], None]]]] = [
        (
            ERROR_CLASS_SUSPICIOUS_VELOCITY,
            [
                lambda b: b.emit_in_range(0, 600, 699),
                lambda b: b.emit_eq_const(0, 59),
                lambda b: b.emit_eq_const(0, 63),
            ],
        ),
        (
            ERROR_CLASS_TRANSIENT_GATEWAY,
            [
                lambda b: b.emit_in_range(0, 100, 199),
                lambda b: b.emit_eq_const(0, 91),
                lambda b: b.emit_eq_const(0, 408),
                lambda b: b.emit_eq_const(0, 429),
                lambda b: b.emit_eq_const(0, 500),
                lambda b: b.emit_eq_const(0, 502),
                lambda b: b.emit_eq_const(0, 503),
                lambda b: b.emit_eq_const(0, 504),
            ],
        ),
        (
            ERROR_CLASS_INSUFFICIENT_FUNDS,
            [
                lambda b: b.emit_in_range(0, 200, 299),
                lambda b: b.emit_eq_const(0, 51),
                lambda b: b.emit_eq_const(0, 61),
            ],
        ),
        (
            ERROR_CLASS_EXPIRED_MANDATE,
            [
                lambda b: b.emit_in_range(0, 300, 399),
                lambda b: b.emit_eq_const(0, 54),
            ],
        ),
        (
            ERROR_CLASS_ABANDONED_AUTH,
            [
                lambda b: b.emit_in_range(0, 400, 499),
                lambda b: b.emit_eq_const(0, 55),
            ],
        ),
    ]

    for cls_id, predicates in branches:
        w.emit_or_predicates(predicates)
        w.if_block(BLOCKTYPE_VOID)
        w.i32_const(cls_id).local_set(1)
        w.else_block()

    w.i32_const(ERROR_CLASS_UNKNOWN).local_set(1)
    for _ in branches:
        w.end()

    w.local_get(1)
    return w.build_body(extra_i32_locals=1)


def _build_compute_backoff_seconds_body() -> bytes:
    """
    Func 2: compute_backoff_seconds(error_code: i32, attempt_count: i32) -> i32.
    Locals:
      0: error_code, 1: attempt_count,
      2: err_class, 3: eff_attempt, 4: shift, 5: base_sec, 6: quad_step
    """
    w = WasmCodeBuilder()

    # Reject negative or retry-exhausted attempts (> 3)
    w.local_get(1).i32_const(0).op(OP_I32_LT_S)
    w.local_get(1).i32_const(MAX_RETRY_ATTEMPTS).op(OP_I32_GT_S)
    w.op(OP_I32_OR)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(0).ret()
    w.end()

    # err_class = classify_error_class(error_code)
    w.local_get(0).call(FUNC_IDX_CLASSIFY_ERROR_CLASS).local_tee(2)
    w.op(OP_I32_EQZ)
    w.local_get(2).i32_const(ERROR_CLASS_SUSPICIOUS_VELOCITY).op(OP_I32_EQ)
    w.op(OP_I32_OR)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(0).ret()
    w.end()

    # eff_attempt = 1 if attempt_count < 1 else attempt_count
    w.local_get(1).i32_const(1).op(OP_I32_LT_S)
    w.if_block(BLOCKTYPE_I32)
    w.i32_const(1)
    w.else_block()
    w.local_get(1)
    w.end()
    w.local_set(3)

    # shift = eff_attempt - 1
    w.local_get(3).i32_const(1).op(OP_I32_SUB).local_set(4)

    # Select (base_sec, quad_step) per retryable error class
    retryable_params: List[Tuple[int, int, int]] = [
        (ERROR_CLASS_TRANSIENT_GATEWAY, 45, 30),
        (ERROR_CLASS_INSUFFICIENT_FUNDS, 300, 300),
        (ERROR_CLASS_EXPIRED_MANDATE, 120, 60),
    ]
    for cls_id, base_sec, quad_step in retryable_params:
        w.local_get(2).i32_const(cls_id).op(OP_I32_EQ)
        w.if_block(BLOCKTYPE_VOID)
        w.i32_const(base_sec).local_set(5)
        w.i32_const(quad_step).local_set(6)
        w.else_block()

    # Default remaining retryable class: ERROR_CLASS_ABANDONED_AUTH (4)
    w.i32_const(15).local_set(5)
    w.i32_const(15).local_set(6)
    for _ in retryable_params:
        w.end()

    # result = (base_sec * (1 << shift)) + (shift * shift * quad_step)
    w.local_get(5)
    w.i32_const(1).local_get(4).op(OP_I32_SHL)
    w.op(OP_I32_MUL)
    w.local_get(4).local_get(4).op(OP_I32_MUL)
    w.local_get(6).op(OP_I32_MUL)
    w.op(OP_I32_ADD)

    return w.build_body(extra_i32_locals=5)


def _build_diagnose_recovery_code_body() -> bytes:
    """
    Func 3: diagnose_recovery_code(error_code: i32, attempt_count: i32, amount_paise: i32, hour_ist: i32) -> i32.
    Locals:
      0: error_code, 1: attempt_count, 2: amount_paise, 3: hour_ist,
      4: err_class, 5: quiet_flag
    """
    w = WasmCodeBuilder()

    # 1. Invalid inputs: amount_paise <= 0 || attempt_count < 0 -> DECISION_SUPPRESS_INVALID (0)
    w.local_get(2).i32_const(0).op(OP_I32_LE_S)
    w.local_get(1).i32_const(0).op(OP_I32_LT_S)
    w.op(OP_I32_OR)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(DECISION_SUPPRESS_INVALID).ret()
    w.end()

    # 2. Classify error_code; UNKNOWN -> DECISION_SUPPRESS_INVALID (0)
    w.local_get(0).call(FUNC_IDX_CLASSIFY_ERROR_CLASS).local_tee(4)
    w.op(OP_I32_EQZ)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(DECISION_SUPPRESS_INVALID).ret()
    w.end()

    # 3. Fraud / velocity anomaly always escalates immediately -> DECISION_ESCALATE_FRAUD (5)
    w.local_get(4).i32_const(ERROR_CLASS_SUSPICIOUS_VELOCITY).op(OP_I32_EQ)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(DECISION_ESCALATE_FRAUD).ret()
    w.end()

    # 4. Retry budget exhausted (> 3) -> DECISION_SUPPRESS_RETRY_EXHAUSTED (6)
    w.local_get(1).i32_const(MAX_RETRY_ATTEMPTS).op(OP_I32_GT_S)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(DECISION_SUPPRESS_RETRY_EXHAUSTED).ret()
    w.end()

    # 5. High-value transaction (> INR 50,000 == 5,000,000 paise) -> DECISION_ESCALATE_HIGH_VALUE (4)
    w.local_get(2).i32_const(HIGH_VALUE_THRESHOLD_PAISE).op(OP_I32_GT_S)
    w.if_block(BLOCKTYPE_VOID)
    w.i32_const(DECISION_ESCALATE_HIGH_VALUE).ret()
    w.end()

    # 6. Strategy routing: TRANSIENT_GATEWAY -> silent DELAYED_RETRY (1);
    #    customer-facing declines -> check is_trai_quiet_hours(hour_ist)
    w.local_get(4).i32_const(ERROR_CLASS_TRANSIENT_GATEWAY).op(OP_I32_EQ)
    w.if_block(BLOCKTYPE_I32)
    w.i32_const(DECISION_DELAYED_RETRY)
    w.else_block()
    w.local_get(3).call(FUNC_IDX_IS_TRAI_QUIET_HOURS).local_tee(5)
    w.i32_const(0).op(OP_I32_NE)
    w.if_block(BLOCKTYPE_I32)
    w.i32_const(DECISION_DEFER_TRAI_QUIET_HOURS)
    w.else_block()
    w.i32_const(DECISION_DISPATCH_PAYMENT_LINK)
    w.end()
    w.end()

    return w.build_body(extra_i32_locals=2)


def assemble_wasm_pos_kernel() -> bytes:
    """Assemble the complete executable WebAssembly v1 module in pure Python."""
    # Type section (ID 1):
    #   Type 0: (i32) -> i32
    #   Type 1: (i32, i32) -> i32
    #   Type 2: (i32, i32, i32, i32) -> i32
    type_items = [
        bytes([FUNC_TYPE_TAG, 1, VALTYPE_I32, 1, VALTYPE_I32]),
        bytes([FUNC_TYPE_TAG, 2, VALTYPE_I32, VALTYPE_I32, 1, VALTYPE_I32]),
        bytes([FUNC_TYPE_TAG, 4, VALTYPE_I32, VALTYPE_I32, VALTYPE_I32, VALTYPE_I32, 1, VALTYPE_I32]),
    ]
    type_section = _encode_section(1, _encode_vector(type_items))

    # Function section (ID 3): func idx -> type idx
    func_type_indices = [
        encode_u32_leb128(0),  # 0: is_trai_quiet_hours
        encode_u32_leb128(0),  # 1: classify_error_class
        encode_u32_leb128(1),  # 2: compute_backoff_seconds
        encode_u32_leb128(2),  # 3: diagnose_recovery_code
    ]
    function_section = _encode_section(3, _encode_vector(func_type_indices))

    # Export section (ID 7): export all diagnostic functions
    export_specs = [
        ("is_trai_quiet_hours", FUNC_IDX_IS_TRAI_QUIET_HOURS),
        ("classify_error_class", FUNC_IDX_CLASSIFY_ERROR_CLASS),
        ("compute_backoff_seconds", FUNC_IDX_COMPUTE_BACKOFF_SECONDS),
        ("diagnose_recovery_code", FUNC_IDX_DIAGNOSE_RECOVERY_CODE),
    ]
    export_items = []
    for name, func_idx in export_specs:
        name_bytes = name.encode("utf-8")
        export_items.append(
            encode_u32_leb128(len(name_bytes))
            + name_bytes
            + bytes([EXPORT_KIND_FUNC])
            + encode_u32_leb128(func_idx)
        )
    export_section = _encode_section(7, _encode_vector(export_items))

    # Code section (ID 10): function bodies in exact function index order
    code_bodies = [
        _build_is_trai_quiet_hours_body(),
        _build_classify_error_class_body(),
        _build_compute_backoff_seconds_body(),
        _build_diagnose_recovery_code_body(),
    ]
    code_section = _encode_section(10, _encode_vector(code_bodies))

    return WASM_MAGIC_VERSION + type_section + function_section + export_section + code_section


# ---------------------------------------------------------------------------
# Python Reference Parity Helpers (mirrors exact WASM VM execution semantics)
# ---------------------------------------------------------------------------
def is_trai_quiet_hours_py(hour_ist: int) -> int:
    """Reference implementation matching WASM ``is_trai_quiet_hours``."""
    return 1 if (hour_ist < TRAI_QUIET_END_HOUR_IST or hour_ist >= TRAI_QUIET_START_HOUR_IST) else 0


def classify_error_class_py(error_code: int) -> int:
    """Reference implementation matching WASM ``classify_error_class``."""
    if (600 <= error_code <= 699) or error_code in (59, 63):
        return ERROR_CLASS_SUSPICIOUS_VELOCITY
    if (100 <= error_code <= 199) or error_code in (91, 408, 429, 500, 502, 503, 504):
        return ERROR_CLASS_TRANSIENT_GATEWAY
    if (200 <= error_code <= 299) or error_code in (51, 61):
        return ERROR_CLASS_INSUFFICIENT_FUNDS
    if (300 <= error_code <= 399) or error_code == 54:
        return ERROR_CLASS_EXPIRED_MANDATE
    if (400 <= error_code <= 499) or error_code == 55:
        return ERROR_CLASS_ABANDONED_AUTH
    return ERROR_CLASS_UNKNOWN


def compute_backoff_seconds_py(error_code: int, attempt_count: int) -> int:
    """Reference implementation matching WASM ``compute_backoff_seconds``."""
    if attempt_count < 0 or attempt_count > MAX_RETRY_ATTEMPTS:
        return 0
    err_class = classify_error_class_py(error_code)
    if err_class in (ERROR_CLASS_UNKNOWN, ERROR_CLASS_SUSPICIOUS_VELOCITY):
        return 0
    eff_attempt = 1 if attempt_count < 1 else attempt_count
    shift = eff_attempt - 1
    profile = BACKOFF_PROFILES[err_class]
    return int(profile["base_sec"]) * (1 << shift) + (shift * shift * int(profile["quad_step_sec"]))


def diagnose_recovery_code_py(error_code: int, attempt_count: int, amount_paise: int, hour_ist: int) -> int:
    """Reference implementation matching WASM ``diagnose_recovery_code``."""
    if amount_paise <= 0 or attempt_count < 0:
        return DECISION_SUPPRESS_INVALID
    err_class = classify_error_class_py(error_code)
    if err_class == ERROR_CLASS_UNKNOWN:
        return DECISION_SUPPRESS_INVALID
    if err_class == ERROR_CLASS_SUSPICIOUS_VELOCITY:
        return DECISION_ESCALATE_FRAUD
    if attempt_count > MAX_RETRY_ATTEMPTS:
        return DECISION_SUPPRESS_RETRY_EXHAUSTED
    if amount_paise > HIGH_VALUE_THRESHOLD_PAISE:
        return DECISION_ESCALATE_HIGH_VALUE
    if err_class == ERROR_CLASS_TRANSIENT_GATEWAY:
        return DECISION_DELAYED_RETRY
    return DECISION_DEFER_TRAI_QUIET_HOURS if is_trai_quiet_hours_py(hour_ist) else DECISION_DISPATCH_PAYMENT_LINK


class WasmPosKernel:
    """Manages the assembled WASM POS diagnostic binary, SHA-256 integrity, and specs."""

    def __init__(self) -> None:
        wasm_bytes = assemble_wasm_pos_kernel()
        if not wasm_bytes.startswith(WASM_MAGIC_VERSION):
            raise RuntimeError("Assembled WASM POS kernel failed magic/version validation")
        if len(wasm_bytes) >= WASM_POS_BINARY_BUDGET_BYTES:
            raise RuntimeError(
                f"WASM POS kernel size {len(wasm_bytes)} exceeds strict <{WASM_POS_BINARY_BUDGET_BYTES} byte budget"
            )
        self._wasm_binary: bytes = wasm_bytes
        self._sha256: str = hashlib.sha256(wasm_bytes).hexdigest()

    def get_wasm_binary(self) -> bytes:
        return self._wasm_binary

    def get_sha256(self) -> str:
        return self._sha256

    def get_metadata(self, safe_demo_mode: Optional[bool] = None) -> Dict[str, Any]:
        if safe_demo_mode is None:
            from backend.app.config import settings
            resolved_safe_demo = bool(settings.SAFE_DEMO_MODE)
        else:
            resolved_safe_demo = bool(safe_demo_mode)

        size_bytes = len(self._wasm_binary)
        return {
            "kernel_name": WASM_POS_KERNEL_NAME,
            "version": WASM_POS_KERNEL_VERSION,
            "wasm_spec": "WebAssembly 1.0 (MVP i32 VM)",
            "binary_size_bytes": size_bytes,
            "budget_limit_bytes": WASM_POS_BINARY_BUDGET_BYTES,
            "within_16kb_budget": size_bytes < WASM_POS_BINARY_BUDGET_BYTES,
            "sha256": self._sha256,
            "etag": f'"{self._sha256}"',
            "wasm_endpoint": "/api/v1/telemetry/wasm-pos-kernel.wasm",
            "exports": EXPORT_SPECS,
            "semantics": {
                "error_classes": ERROR_CLASSES,
                "decision_codes": DECISION_CODES,
                "backoff_profiles": BACKOFF_PROFILES,
                "canonical_error_codes": CANONICAL_ERROR_CODE_EXAMPLES,
                "thresholds": {
                    "max_retry_attempts": MAX_RETRY_ATTEMPTS,
                    "high_value_threshold_paise": HIGH_VALUE_THRESHOLD_PAISE,
                    "high_value_threshold_inr": HIGH_VALUE_THRESHOLD_PAISE / 100.0,
                    "trai_quiet_start_hour_ist": TRAI_QUIET_START_HOUR_IST,
                    "trai_quiet_end_hour_ist": TRAI_QUIET_END_HOUR_IST,
                },
                "trai_quiet_hours_note": (
                    "Customer-facing recovery outreach (INSUFFICIENT_FUNDS, EXPIRED_MANDATE, ABANDONED_AUTH) "
                    "is deferred during 21:00-08:59 IST; silent backend switch retries (TRANSIENT_GATEWAY) "
                    "are permitted 24x7."
                ),
            },
            "safe_demo_mode": resolved_safe_demo,
            "safe_demo_mode_note": (
                "SAFE_DEMO_MODE=True: Deterministic POS WASM kernel executes purely in-sandbox with zero live bank "
                "or customer-outreach side effects; authoritative financial mutations always remain server-side CAS/Cedar gated."
                if resolved_safe_demo
                else "SAFE_DEMO_MODE=False: Production edge advisory kernel; POS clients verify SHA-256 before "
                "instantiation and server-side PolicyEngine/CAS locks remain authoritative."
            ),
        }


wasm_pos_kernel = WasmPosKernel()
