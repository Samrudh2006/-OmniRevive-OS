"""
OmniRevive-OS :: Phase 3 Executable On-Device WASM POS Diagnostic Kernel Tests
=============================================================================
Fetches the actual served `.wasm` binary via FastAPI TestClient, verifies SHA-256
and metadata integrity against `/api/v1/telemetry/wasm-pos-kernel/meta`, inspects
real WebAssembly v1 bytecode structure, and executes the served binary inside real
Node.js `WebAssembly.instantiate(...)` across every decision branch.
"""

import hashlib
import json
import shutil
import subprocess
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import app, create_app
from backend.app.streaming.wasm_pos_kernel import (
    BACKOFF_PROFILES,
    DECISION_DELAYED_RETRY,
    DECISION_DEFER_TRAI_QUIET_HOURS,
    DECISION_DISPATCH_PAYMENT_LINK,
    DECISION_ESCALATE_FRAUD,
    DECISION_ESCALATE_HIGH_VALUE,
    DECISION_SUPPRESS_INVALID,
    DECISION_SUPPRESS_RETRY_EXHAUSTED,
    ERROR_CLASS_ABANDONED_AUTH,
    ERROR_CLASS_EXPIRED_MANDATE,
    ERROR_CLASS_INSUFFICIENT_FUNDS,
    ERROR_CLASS_SUSPICIOUS_VELOCITY,
    ERROR_CLASS_TRANSIENT_GATEWAY,
    ERROR_CLASS_UNKNOWN,
    HIGH_VALUE_THRESHOLD_PAISE,
    WASM_MAGIC_VERSION,
    WASM_POS_BINARY_BUDGET_BYTES,
    classify_error_class_py,
    compute_backoff_seconds_py,
    diagnose_recovery_code_py,
    encode_s32_leb128,
    encode_u32_leb128,
    is_trai_quiet_hours_py,
)


def _read_u32_leb128(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if (byte & 0x80) == 0:
            return result, offset
        shift += 7


def _run_node_wasm_calls(wasm_bytes: bytes, calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Instantiate the exact served WASM bytes in Node.js and execute exported VM functions."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js runtime is required to execute real WebAssembly tests"

    payload_json = json.dumps(calls)
    js_script = (
        "const fs = require('fs');\n"
        "const wasmBuf = fs.readFileSync(0);\n"
        "const calls = JSON.parse(process.argv[1]);\n"
        "WebAssembly.instantiate(wasmBuf, {})\n"
        "  .then(({ module, instance }) => {\n"
        "    const exportsList = WebAssembly.Module.exports(module).map(e => ({ name: e.name, kind: e.kind }));\n"
        "    const results = calls.map(c => {\n"
        "      const fn = instance.exports[c.fn];\n"
        "      if (typeof fn !== 'function') {\n"
        "        throw new Error('Missing WASM export: ' + c.fn);\n"
        "      }\n"
        "      return fn(...c.args);\n"
        "    });\n"
        "    process.stdout.write(JSON.stringify({ exports: exportsList, results }));\n"
        "  })\n"
        "  .catch(err => {\n"
        "    process.stderr.write(String(err && err.stack ? err.stack : err));\n"
        "    process.exit(1);\n"
        "  });\n"
    )
    proc = subprocess.run(
        [node_bin, "-e", js_script, payload_json],
        input=wasm_bytes,
        capture_output=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node WebAssembly execution failed: {proc.stderr.decode('utf-8', errors='replace')}"
    return json.loads(proc.stdout.decode("utf-8"))


def test_wasm_pos_kernel_served_binary_sha256_and_metadata():
    """Verify served .wasm bytes, media_type, SHA-256 header/ETag, <16KB budget, and /meta specs."""
    with TestClient(app) as client:
        resp_wasm = client.get("/api/v1/telemetry/wasm-pos-kernel.wasm")
        resp_meta = client.get("/api/v1/telemetry/wasm-pos-kernel/meta")

    assert resp_wasm.status_code == 200
    assert resp_wasm.headers["content-type"] == "application/wasm"

    wasm_bytes = resp_wasm.content
    assert wasm_bytes.startswith(WASM_MAGIC_VERSION)
    assert 64 < len(wasm_bytes) < WASM_POS_BINARY_BUDGET_BYTES

    actual_sha256 = hashlib.sha256(wasm_bytes).hexdigest()
    assert resp_wasm.headers.get("x-wasm-sha256") == actual_sha256
    assert resp_wasm.headers.get("etag") == f'"{actual_sha256}"'
    assert resp_wasm.headers.get("x-wasm-size-bytes") == str(len(wasm_bytes))

    assert resp_meta.status_code == 200
    meta_envelope = resp_meta.json()
    assert meta_envelope["success"] is True
    assert "trace_id" in meta_envelope

    meta = meta_envelope["data"]
    assert meta["binary_size_bytes"] == len(wasm_bytes)
    assert meta["binary_size_bytes"] < 16384
    assert meta["budget_limit_bytes"] == 16384
    assert meta["within_16kb_budget"] is True
    assert meta["sha256"] == actual_sha256
    assert meta["etag"] == f'"{actual_sha256}"'

    export_names = {spec["name"] for spec in meta["exports"]}
    assert {
        "diagnose_recovery_code",
        "compute_backoff_seconds",
        "is_trai_quiet_hours",
        "classify_error_class",
    }.issubset(export_names)

    semantics = meta["semantics"]
    assert set(semantics["error_classes"].keys()) == {"0", "1", "2", "3", "4", "5"}
    assert set(semantics["decision_codes"].keys()) == {"0", "1", "2", "3", "4", "5", "6"}
    assert set(semantics["backoff_profiles"].keys()) == {"0", "1", "2", "3", "4", "5"}
    assert semantics["thresholds"]["high_value_threshold_paise"] == HIGH_VALUE_THRESHOLD_PAISE
    assert semantics["thresholds"]["max_retry_attempts"] == 3
    assert isinstance(meta["safe_demo_mode"], bool)
    assert "SAFE_DEMO_MODE" in meta["safe_demo_mode_note"]


def test_wasm_pos_meta_reflects_safe_demo_mode_false():
    """Verify /wasm-pos-kernel.wasm and /meta stay mounted and report SAFE_DEMO_MODE=False accurately."""
    strict_app = create_app(Settings(SAFE_DEMO_MODE=False))
    with TestClient(strict_app) as strict_client:
        resp_wasm = strict_client.get("/api/v1/telemetry/wasm-pos-kernel.wasm")
        resp_meta = strict_client.get("/api/v1/telemetry/wasm-pos-kernel/meta")

    assert resp_wasm.status_code == 200
    assert resp_meta.status_code == 200
    meta = resp_meta.json()["data"]
    assert meta["safe_demo_mode"] is False
    assert "SAFE_DEMO_MODE=False" in meta["safe_demo_mode_note"]
    assert meta["sha256"] == hashlib.sha256(resp_wasm.content).hexdigest()


def test_wasm_pos_binary_sections_and_non_stub_instructions():
    """Parse served WASM v1 sections to verify genuine non-stub function bodies."""
    with TestClient(app) as client:
        wasm_bytes = client.get("/api/v1/telemetry/wasm-pos-kernel.wasm").content

    offset = 8  # Skip \x00asm\x01\x00\x00\x00
    sections: Dict[int, bytes] = {}
    while offset < len(wasm_bytes):
        sec_id = wasm_bytes[offset]
        offset += 1
        sec_len, offset = _read_u32_leb128(wasm_bytes, offset)
        sections[sec_id] = wasm_bytes[offset : offset + sec_len]
        offset += sec_len

    assert offset == len(wasm_bytes)
    assert [1, 3, 7, 10] == sorted(sections.keys())

    # Inspect Code section (ID 10) to confirm real multi-instruction VM bodies (never `i32.const 0; end`)
    code_sec = sections[10]
    body_count, pos = _read_u32_leb128(code_sec, 0)
    assert body_count == 4
    bodies: List[bytes] = []
    for _ in range(body_count):
        body_len, pos = _read_u32_leb128(code_sec, pos)
        body = code_sec[pos : pos + body_len]
        pos += body_len
        bodies.append(body)
        # Ensure none of the functions is a minimal i32.const 0 stub (\x00\x41\x00\x0b)
        assert body != b"\x00\x41\x00\x0b"
        assert len(body) > 10
    assert pos == len(code_sec)

    # Verify LEB128 encoders handle sign-bit boundaries accurately
    assert encode_u32_leb128(0) == b"\x00"
    assert encode_s32_leb128(64) == b"\xc0\x00"
    assert encode_s32_leb128(-1) == b"\x7f"
    assert encode_s32_leb128(5_000_000) == b"\xc0\x96\xb1\x02"


def test_node_wasm_trai_quiet_hours_exact_boundaries():
    """Execute served WASM in Node.js to verify TRAI quiet hours boundaries (8, 9, 20, 21) and full 24h cycle."""
    with TestClient(app) as client:
        wasm_bytes = client.get("/api/v1/telemetry/wasm-pos-kernel.wasm").content

    hours = [-5, -1, 0, 7, 8, 9, 10, 14, 19, 20, 21, 22, 23, 24, 29]
    calls = [{"fn": "is_trai_quiet_hours", "args": [h]} for h in hours]
    node_out = _run_node_wasm_calls(wasm_bytes, calls)

    exported_fn_names = {e["name"] for e in node_out["exports"] if e["kind"] == "function"}
    assert {
        "is_trai_quiet_hours",
        "classify_error_class",
        "compute_backoff_seconds",
        "diagnose_recovery_code",
    }.issubset(exported_fn_names)

    results_by_hour = dict(zip(hours, node_out["results"]))
    assert results_by_hour[8] == 1
    assert results_by_hour[9] == 0
    assert results_by_hour[20] == 0
    assert results_by_hour[21] == 1
    assert results_by_hour[0] == 1
    assert results_by_hour[23] == 1
    assert results_by_hour[14] == 0
    assert results_by_hour[-1] == 1
    assert results_by_hour[24] == 1

    for h in hours:
        assert results_by_hour[h] == is_trai_quiet_hours_py(h)


def test_node_wasm_error_classes_and_all_decision_branches():
    """Execute served WASM in Node.js across error classes, TRAI quiet hours, retry exhaustion, high-value & fraud."""
    with TestClient(app) as client:
        wasm_bytes = client.get("/api/v1/telemetry/wasm-pos-kernel.wasm").content

    class_cases = [
        (100, ERROR_CLASS_TRANSIENT_GATEWAY),
        (102, ERROR_CLASS_TRANSIENT_GATEWAY),
        (199, ERROR_CLASS_TRANSIENT_GATEWAY),
        (91, ERROR_CLASS_TRANSIENT_GATEWAY),
        (408, ERROR_CLASS_TRANSIENT_GATEWAY),
        (429, ERROR_CLASS_TRANSIENT_GATEWAY),
        (500, ERROR_CLASS_TRANSIENT_GATEWAY),
        (502, ERROR_CLASS_TRANSIENT_GATEWAY),
        (503, ERROR_CLASS_TRANSIENT_GATEWAY),
        (504, ERROR_CLASS_TRANSIENT_GATEWAY),
        (200, ERROR_CLASS_INSUFFICIENT_FUNDS),
        (202, ERROR_CLASS_INSUFFICIENT_FUNDS),
        (51, ERROR_CLASS_INSUFFICIENT_FUNDS),
        (61, ERROR_CLASS_INSUFFICIENT_FUNDS),
        (300, ERROR_CLASS_EXPIRED_MANDATE),
        (303, ERROR_CLASS_EXPIRED_MANDATE),
        (54, ERROR_CLASS_EXPIRED_MANDATE),
        (400, ERROR_CLASS_ABANDONED_AUTH),
        (402, ERROR_CLASS_ABANDONED_AUTH),
        (499, ERROR_CLASS_ABANDONED_AUTH),
        (55, ERROR_CLASS_ABANDONED_AUTH),
        (600, ERROR_CLASS_SUSPICIOUS_VELOCITY),
        (601, ERROR_CLASS_SUSPICIOUS_VELOCITY),
        (59, ERROR_CLASS_SUSPICIOUS_VELOCITY),
        (63, ERROR_CLASS_SUSPICIOUS_VELOCITY),
        (0, ERROR_CLASS_UNKNOWN),
        (-1, ERROR_CLASS_UNKNOWN),
        (999, ERROR_CLASS_UNKNOWN),
    ]

    decision_cases = [
        # Transient gateway -> silent delayed retry (permitted 24x7 when <=3 attempts & <= INR 50k)
        ((504, 1, 100_000, 14), DECISION_DELAYED_RETRY),
        ((102, 3, 5_000_000, 21), DECISION_DELAYED_RETRY),
        ((408, 0, 250_000, 8), DECISION_DELAYED_RETRY),
        # Customer-facing declines -> active TRAI window (9..20) dispatches payment link
        ((200, 1, 100_000, 9), DECISION_DISPATCH_PAYMENT_LINK),
        ((300, 2, 5_000_000, 20), DECISION_DISPATCH_PAYMENT_LINK),
        ((402, 1, 50_000, 14), DECISION_DISPATCH_PAYMENT_LINK),
        # Customer-facing declines -> quiet TRAI window (8, 21, 0, 23) defers outreach
        ((200, 1, 100_000, 8), DECISION_DEFER_TRAI_QUIET_HOURS),
        ((300, 1, 100_000, 21), DECISION_DEFER_TRAI_QUIET_HOURS),
        ((400, 2, 100_000, 0), DECISION_DEFER_TRAI_QUIET_HOURS),
        ((55, 1, 100_000, 23), DECISION_DEFER_TRAI_QUIET_HOURS),
        # High-value escalation (> 5,000,000 paise = > INR 50,000)
        ((504, 1, 5_000_001, 14), DECISION_ESCALATE_HIGH_VALUE),
        ((200, 1, 7_500_000, 14), DECISION_ESCALATE_HIGH_VALUE),
        ((300, 2, 10_000_000, 8), DECISION_ESCALATE_HIGH_VALUE),
        # Retry exhaustion (attempt_count > 3)
        ((504, 4, 100_000, 14), DECISION_SUPPRESS_RETRY_EXHAUSTED),
        ((200, 4, 6_000_000, 14), DECISION_SUPPRESS_RETRY_EXHAUSTED),
        ((400, 5, 100_000, 9), DECISION_SUPPRESS_RETRY_EXHAUSTED),
        # Fraud / velocity anomaly always escalates immediately
        ((600, 1, 100_000, 14), DECISION_ESCALATE_FRAUD),
        ((601, 4, 100_000, 21), DECISION_ESCALATE_FRAUD),
        ((59, 1, 7_000_000, 8), DECISION_ESCALATE_FRAUD),
        ((63, 2, 100_000, 12), DECISION_ESCALATE_FRAUD),
        # Invalid inputs or unknown error code -> suppressed
        ((999, 1, 100_000, 14), DECISION_SUPPRESS_INVALID),
        ((504, 1, 0, 14), DECISION_SUPPRESS_INVALID),
        ((504, 1, -500, 14), DECISION_SUPPRESS_INVALID),
        ((504, -1, 100_000, 14), DECISION_SUPPRESS_INVALID),
    ]

    calls = [{"fn": "classify_error_class", "args": [code]} for code, _ in class_cases]
    calls.extend({"fn": "diagnose_recovery_code", "args": list(args)} for args, _ in decision_cases)

    node_out = _run_node_wasm_calls(wasm_bytes, calls)
    results = node_out["results"]

    class_results = results[: len(class_cases)]
    decision_results = results[len(class_cases) :]

    for (code, expected_cls), actual_cls in zip(class_cases, class_results):
        assert actual_cls == expected_cls, f"classify_error_class({code}) returned {actual_cls}, expected {expected_cls}"
        assert actual_cls == classify_error_class_py(code)

    for (args, expected_dec), actual_dec in zip(decision_cases, decision_results):
        assert actual_dec == expected_dec, f"diagnose_recovery_code{args} returned {actual_dec}, expected {expected_dec}"
        assert actual_dec == diagnose_recovery_code_py(*args)


def test_node_wasm_backoff_progression():
    """Execute served WASM in Node.js to verify monotonic backoff progression and exhaustion cutoff."""
    with TestClient(app) as client:
        wasm_bytes = client.get("/api/v1/telemetry/wasm-pos-kernel.wasm").content

    expected_schedules = {
        504: [45, 45, 120, 300, 0, 0],     # TRANSIENT_GATEWAY
        102: [45, 45, 120, 300, 0, 0],     # UPI_U30_DEGRADATION
        200: [300, 300, 900, 2400, 0, 0],  # INSUFFICIENT_FUNDS
        300: [120, 120, 300, 720, 0, 0],   # EXPIRED_MANDATE
        400: [15, 15, 45, 120, 0, 0],      # ABANDONED_AUTH
        600: [0, 0, 0, 0, 0, 0],           # SUSPICIOUS_VELOCITY
        999: [0, 0, 0, 0, 0, 0],           # UNKNOWN
    }
    attempts = [0, 1, 2, 3, 4, -1]

    calls = [
        {"fn": "compute_backoff_seconds", "args": [code, att]}
        for code in expected_schedules
        for att in attempts
    ]
    node_out = _run_node_wasm_calls(wasm_bytes, calls)

    idx = 0
    for code, expected_list in expected_schedules.items():
        actual_list = node_out["results"][idx : idx + len(attempts)]
        idx += len(attempts)
        assert actual_list == expected_list, f"Backoff mismatch for error_code={code}: {actual_list} != {expected_list}"
        for att, actual in zip(attempts, actual_list):
            assert actual == compute_backoff_seconds_py(code, att)

        # Verify strictly increasing backoff across attempts 1 -> 2 -> 3 for retryable classes
        if code in (504, 102, 200, 300, 400):
            assert 0 < actual_list[1] < actual_list[2] < actual_list[3]
            assert actual_list[4] == 0

    # Verify BACKOFF_PROFILES metadata matches executed WASM output
    assert BACKOFF_PROFILES[ERROR_CLASS_TRANSIENT_GATEWAY]["schedule_by_attempt"] == {"1": 45, "2": 120, "3": 300, "4": 0}
    assert BACKOFF_PROFILES[ERROR_CLASS_INSUFFICIENT_FUNDS]["schedule_by_attempt"] == {"1": 300, "2": 900, "3": 2400, "4": 0}
    assert BACKOFF_PROFILES[ERROR_CLASS_EXPIRED_MANDATE]["schedule_by_attempt"] == {"1": 120, "2": 300, "3": 720, "4": 0}
    assert BACKOFF_PROFILES[ERROR_CLASS_ABANDONED_AUTH]["schedule_by_attempt"] == {"1": 15, "2": 45, "3": 120, "4": 0}
