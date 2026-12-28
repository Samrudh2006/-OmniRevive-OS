"""
Phase 1 Test Suite: Cross-Border Account-to-Account (A2A) Recovery
Corridors: UPI_PAYNOW_SG (Singapore PayNow) & UPI_NIPL_AE (UAE NIPL / Aani)
Covers strict corridor specs, proxy/account/MOD-97/MOD-11 validation,
ISO 20022 pacs.008.001.08 payload generation (JSON + XML),
failover orchestration, TRAI quiet-hours awareness, fail-closed SRE_Admin auth,
HTTP 422 invalid input rejection, CAS idempotency, and audit ledger masking.
"""

import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.gateways.fx_arbitrage_engine import (
    CROSS_BORDER_A2A_CORRIDORS,
    CROSS_BORDER_RAILS,
    ISO20022_PACS008_NAMESPACE,
    SPOT_FX_RATES,
    CrossBorderFXArbitrageEngine,
    CrossBorderValidationError,
    fx_arbitrage_engine,
    generate_pacs008_payload,
    validate_corridor_identifier,
    validate_cross_border_currency_pair,
    validate_nipl_identifier,
    validate_paynow_identifier,
)
from backend.app.main import app
from backend.app.services.bank_health_pulse import bank_health_pulse_sensor

client = TestClient(app)


def _ist_epoch(year: int, month: int, day: int, hour_ist: int, minute_ist: int = 0) -> float:
    """Builds a deterministic UTC epoch corresponding to a specific IST wall-clock time (UTC+05:30)."""
    utc_dt = datetime(year, month, day, hour_ist, minute_ist, 0, tzinfo=timezone.utc)
    return utc_dt.timestamp() - (5.5 * 3600)


# ---------------------------------------------------------------------------
# 1. Backwards Compatibility & Corridor Specifications
# ---------------------------------------------------------------------------

def test_backwards_compatibility_of_existing_fx_engine_symbols():
    assert set(["USD", "EUR", "GBP", "AED", "SGD", "INR"]).issubset(SPOT_FX_RATES.keys())
    assert len(CROSS_BORDER_RAILS) == 4
    assert fx_arbitrage_engine.get_spot_fx_rate("SGD")["spot_rate_inr"] == 65.30
    van = CrossBorderFXArbitrageEngine.generate_localized_van("AED", "Gulf Client", 500.0)
    assert van["virtual_account"]["rail"] == "UAE_CENTRAL_BANK_IPI"
    arb = fx_arbitrage_engine.evaluate_cross_border_arbitrage(1000.0, "SGD", "SG Client")
    assert len(arb["all_rail_comparisons"]) == 4
    assert arb["optimal_rail_selected"] == "WISE_VAN_B2B"


def test_corridor_specs_integrity():
    corridors = fx_arbitrage_engine.get_cross_border_corridors()
    assert set(corridors.keys()) == {"UPI_PAYNOW_SG", "UPI_NIPL_AE"}

    sg = corridors["UPI_PAYNOW_SG"]
    assert sg["iso_message_type"] == "pacs.008.001.08"
    assert sg["settlement_method"] == "CLRG"
    assert set(sg["supported_currency_pairs"]) == {"INR/SGD", "SGD/INR"}
    assert set(sg["supported_identifier_types"]) == {
        "SG_MOBILE_E164",
        "SG_UEN",
        "SG_NRIC_FIN",
        "UPI_VPA",
    }
    assert len(sg["failover_rails"]) == 3

    ae = corridors["UPI_NIPL_AE"]
    assert ae["iso_message_type"] == "pacs.008.001.08"
    assert ae["settlement_method"] == "CLRG"
    assert set(ae["supported_currency_pairs"]) == {"INR/AED", "AED/INR"}
    assert set(ae["supported_identifier_types"]) == {
        "AE_IBAN",
        "AE_MOBILE_E164",
        "UPI_VPA",
    }
    assert len(ae["failover_rails"]) == 3


# ---------------------------------------------------------------------------
# 2. PayNow (UPI_PAYNOW_SG) Identifier Validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "identifier,expected_type",
    [
        ("+6591234567", "SG_MOBILE_E164"),
        ("+6587654321", "SG_MOBILE_E164"),
        ("53123456A", "SG_UEN"),       # 9-char ROB UEN
        ("202619821M", "SG_UEN"),      # 10-char ROC UEN
        ("199912345K", "SG_UEN"),      # 10-char ROC UEN (19xx)
        ("T08LL1234A", "SG_UEN"),      # 10-char Other UEN
        ("S99SS0001B", "SG_UEN"),      # 10-char Other UEN
        ("S1234567D", "SG_NRIC_FIN"),  # Valid S-series NRIC (MOD-11)
        ("T0123456G", "SG_NRIC_FIN"),  # Valid T-series NRIC (MOD-11)
        ("F7654321Q", "SG_NRIC_FIN"),  # Valid F-series FIN (MOD-11)
        ("G1234567X", "SG_NRIC_FIN"),  # Valid G-series FIN (MOD-11)
        ("M1234567K", "SG_NRIC_FIN"),  # Valid M-series FIN (MOD-11)
        ("arjun.mehta@okicici", "UPI_VPA"),
        ("ab@sbi", "UPI_VPA"),
    ],
)
def test_paynow_valid_identifiers(identifier, expected_type):
    res = validate_paynow_identifier(identifier)
    assert res["valid"] is True
    assert res["identifier_type"] == expected_type


@pytest.mark.parametrize(
    "bad_identifier",
    [
        "",
        "   ",
        "+6561234567",                 # SG landline 6xxx, not mobile
        "+6512345678",                 # Invalid SG mobile prefix
        "+659123456",                  # Too short
        "+65912345678",                # Too long
        "6591234567",                  # Missing +
        "+65 9123 4567",               # Not strict E.164
        "1234567A",                    # 8-char UEN (invalid)
        "2026198210M",                 # 11-char UEN (invalid)
        "999912345A",                  # Invalid ROC year
        "S1234567Z",                   # Bad NRIC MOD-11 checksum
        "T0123456A",                   # Bad T-NRIC checksum
        "F7654321X",                   # Bad F-FIN checksum
        "G1234567M",                   # Bad G-FIN checksum
        "M1234567M",                   # Bad M-FIN checksum (M uses J instead of M)
        "alice@gmail.com",             # Email, not UPI VPA
        "bad..vpa@okicici",            # Double dot in VPA local part
        "AE070331234567890123456",     # UAE IBAN rejected on PayNow
        "+971501234567",               # UAE mobile rejected on PayNow
    ],
)
def test_paynow_invalid_identifiers_rejected(bad_identifier):
    with pytest.raises(CrossBorderValidationError):
        validate_paynow_identifier(bad_identifier)


# ---------------------------------------------------------------------------
# 3. UAE NIPL (UPI_NIPL_AE) Identifier Validation (MOD-97 IBAN, +971, VPA)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "identifier,expected_type",
    [
        ("AE070331234567890123456", "AE_IBAN"),
        ("ae070331234567890123456", "AE_IBAN"),
        ("AE900261012345678901234", "AE_IBAN"),
        ("+971501234567", "AE_MOBILE_E164"),
        ("+971559876543", "AE_MOBILE_E164"),
        ("merchant.dubai@ybl", "UPI_VPA"),
        ("omnirevive@okaxis", "UPI_VPA"),
    ],
)
def test_nipl_valid_identifiers(identifier, expected_type):
    res = validate_nipl_identifier(identifier)
    assert res["valid"] is True
    assert res["identifier_type"] == expected_type


@pytest.mark.parametrize(
    "bad_identifier",
    [
        "",
        "AE080331234567890123456",     # 1-digit IBAN check failure (MOD-97 != 1)
        "AE210260001012345678901",     # MOD-97 == 4
        "AE000331234567890123456",     # Check digits 00 prohibited
        "AE990331234567890123456",     # Check digits 99 prohibited
        "AE07033123456789012345",      # 22 chars (too short)
        "AE0703312345678901234567",    # 24 chars (too long)
        "AE2902600000ABCDEF01234",     # Non-numeric BBAN characters
        "DE89370400440532013000",      # German IBAN, not AE
        "+97141234567",                # Dubai landline 04, not mobile
        "+97150123456",                # Too short
        "971501234567",                # Missing +
        "user@company.ae",             # Email, not VPA
        "+6591234567",                 # SG mobile rejected on NIPL
        "202619821M",                  # SG UEN rejected on NIPL
        "S1234567D",                   # SG NRIC rejected on NIPL
    ],
)
def test_nipl_invalid_identifiers_rejected(bad_identifier):
    with pytest.raises(CrossBorderValidationError):
        validate_nipl_identifier(bad_identifier)


# ---------------------------------------------------------------------------
# 4. Amount & Currency Pair Validation
# ---------------------------------------------------------------------------

def test_currency_pair_and_amount_validation():
    fx_sg = validate_cross_border_currency_pair("UPI_PAYNOW_SG", 100.0, "SGD", "INR")
    assert fx_sg["instructed_amount"] == 100.0
    assert fx_sg["settlement_amount"] == 6530.0

    fx_sg_rev = validate_cross_border_currency_pair("UPI_PAYNOW_SG", 6530.0, "INR", "SGD")
    assert fx_sg_rev["settlement_amount"] == 100.0

    fx_ae = validate_cross_border_currency_pair("UPI_NIPL_AE", 200.0, "AED", "INR")
    assert fx_ae["settlement_amount"] == 4730.0

    for bad_amt in (0, -10.0, float("nan"), float("inf"), True, 0.001):
        with pytest.raises(CrossBorderValidationError):
            validate_cross_border_currency_pair("UPI_PAYNOW_SG", bad_amt, "SGD", "INR")

    for src, tgt in [("SGD", "AED"), ("USD", "INR"), ("INR", "INR"), ("AED", "INR")]:
        with pytest.raises(CrossBorderValidationError):
            validate_cross_border_currency_pair("UPI_PAYNOW_SG", 100.0, src, tgt)

    for src, tgt in [("SGD", "INR"), ("USD", "AED"), ("AED", "AED")]:
        with pytest.raises(CrossBorderValidationError):
            validate_cross_border_currency_pair("UPI_NIPL_AE", 100.0, src, tgt)

    with pytest.raises(CrossBorderValidationError):
        validate_corridor_identifier("UNKNOWN_CORRIDOR", "+6591234567")


# ---------------------------------------------------------------------------
# 5. ISO 20022 pacs.008.001.08 Payload Generation (JSON + XML)
# ---------------------------------------------------------------------------

def test_pacs008_payload_generation_for_paynow_and_nipl():
    sg_iso = generate_pacs008_payload(
        corridor_id="UPI_PAYNOW_SG",
        amount=150.0,
        source_currency="SGD",
        target_currency="INR",
        debtor_account="+6591234567",
        creditor_account="merchant@okicici",
        debtor_name="Wei Ming Tan",
        creditor_name="Acme India Pvt Ltd",
        payment_id="pay_sg_001",
        remittance_info="Invoice #42 & SaaS <Renewal>",
        purpose_code="P0802",
    )
    doc = sg_iso["pacs_008"]["Document"]["FIToFICstmrCdtTrf"]
    grp = doc["GrpHdr"]
    tx = doc["CdtTrfTxInf"][0]

    assert 1 <= len(grp["MsgId"]) <= 35
    assert grp["SttlmInf"]["SttlmMtd"] == "CLRG"
    assert tx["PmtId"]["EndToEndId"] == "pay_sg_001"
    parsed_uetr = uuid.UUID(tx["PmtId"]["UETR"])
    assert parsed_uetr.version == 4
    assert tx["IntrBkSttlmAmt"] == {"Ccy": "INR", "Value": "9795.00"}
    assert tx["DbtrAcct"]["Id"]["Othr"]["Id"] == "+6591234567"
    assert tx["DbtrAcct"]["Id"]["Othr"]["SchmeNm"]["Prtry"] == "SG_MOBILE_E164"
    assert tx["CdtrAcct"]["Id"]["Othr"]["Id"] == "merchant@okicici"
    assert tx["RmtInf"]["Ustrd"] == ["Invoice #42 & SaaS <Renewal>"]

    # Parse generated XML and verify namespace + required ISO 20022 tags
    ns = {"pacs": ISO20022_PACS008_NAMESPACE}
    root = ET.fromstring(sg_iso["xml_payload"])
    assert root.find(".//pacs:MsgId", ns).text == grp["MsgId"]
    assert root.find(".//pacs:SttlmMtd", ns).text == "CLRG"
    assert root.find(".//pacs:EndToEndId", ns).text == "pay_sg_001"
    assert root.find(".//pacs:UETR", ns).text == tx["PmtId"]["UETR"]
    amt_el = root.find(".//pacs:IntrBkSttlmAmt", ns)
    assert amt_el.attrib["Ccy"] == "INR"
    assert amt_el.text == "9795.00"
    assert root.find(".//pacs:DbtrAcct/pacs:Id/pacs:Othr/pacs:Id", ns).text == "+6591234567"
    assert root.find(".//pacs:CdtrAcct/pacs:Id/pacs:Othr/pacs:Id", ns).text == "merchant@okicici"
    assert root.find(".//pacs:RmtInf/pacs:Ustrd", ns).text == "Invoice #42 & SaaS <Renewal>"

    # NIPL AE IBAN uses ISO 20022 <IBAN> choice inside DbtrAcct
    ae_iso = generate_pacs008_payload(
        corridor_id="UPI_NIPL_AE",
        amount=500.0,
        source_currency="AED",
        target_currency="INR",
        debtor_account="AE070331234567890123456",
        creditor_account="exports@hdfcbank",
        payment_id="pay_ae_001",
    )
    ae_tx = ae_iso["pacs_008"]["Document"]["FIToFICstmrCdtTrf"]["CdtTrfTxInf"][0]
    assert ae_tx["DbtrAcct"]["Id"] == {"IBAN": "AE070331234567890123456"}
    ae_root = ET.fromstring(ae_iso["xml_payload"])
    assert ae_root.find(".//pacs:DbtrAcct/pacs:Id/pacs:IBAN", ns).text == "AE070331234567890123456"


def test_same_debtor_and_creditor_rejected():
    with pytest.raises(CrossBorderValidationError):
        generate_pacs008_payload(
            corridor_id="UPI_PAYNOW_SG",
            amount=100.0,
            source_currency="SGD",
            target_currency="INR",
            debtor_account="same@okicici",
            creditor_account="SAME@OKICICI",
        )


# ---------------------------------------------------------------------------
# 6. Settlement Failover Orchestration & TRAI Quiet-Hours Awareness
# ---------------------------------------------------------------------------

def test_failover_orchestration_and_trai_quiet_hours(monkeypatch):
    day_epoch = _ist_epoch(2026, 12, 1, 14, 0)    # 14:00 IST (active window)
    night_epoch = _ist_epoch(2026, 12, 1, 23, 30) # 23:30 IST (TRAI quiet hours)

    # 1. Daytime nominal -> primary rail selected, no deferral, explicit is_live_bank_rail=False
    nom = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_PAYNOW_SG",
        amount=250.0,
        source_currency="SGD",
        target_currency="INR",
        debtor_account="202619821M",
        creditor_account="merchant@okicici",
        current_epoch=day_epoch,
    )
    assert nom["is_live_bank_rail"] is False
    assert nom["safe_demo_mode"] is True
    assert nom["failover_triggered"] is False
    assert nom["selected_rail"]["rail_id"] == "UPI_PAYNOW_SG_DIRECT"
    assert nom["trai_compliance"]["outreach_deferred"] is False
    assert nom["recovery_status"] == "PRIMARY_RECOVERED_SIMULATED"

    # 2. Explicit failed primary rail -> deterministic failover to SG_FAST_LOCAL_VAN
    fo = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_PAYNOW_SG",
        amount=250.0,
        source_currency="SGD",
        target_currency="INR",
        debtor_account="S1234567D",
        creditor_account="merchant@okicici",
        failed_rail="UPI_PAYNOW_SG_DIRECT",
        current_epoch=day_epoch,
    )
    assert fo["failover_triggered"] is True
    assert fo["selected_rail"]["rail_id"] == "SG_FAST_LOCAL_VAN"
    assert fo["recovery_status"] == "FAILOVER_RECOVERED_SIMULATED"
    assert fo["failover_trace"][0]["status"] == "SKIPPED_DEGRADED"
    assert fo["failover_trace"][1]["status"] == "SELECTED"

    # 3. Bank health pulse degradation >= 0.70 on UPI_NPCI triggers automatic failover
    monkeypatch.setattr(bank_health_pulse_sensor, "get_bank_degradation", lambda _b: 0.85)
    pulse_fo = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_NIPL_AE",
        amount=400.0,
        source_currency="AED",
        target_currency="INR",
        debtor_account="+971501234567",
        creditor_account="merchant@okicici",
        current_epoch=day_epoch,
    )
    assert pulse_fo["failover_triggered"] is True
    assert pulse_fo["selected_rail"]["rail_id"] == "UAE_IPI_LOCAL_VAN"
    monkeypatch.undo()

    # 4. TRAI Quiet Hours (23:30 IST): automated outreach deferred
    quiet_deferred = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_NIPL_AE",
        amount=100.0,
        source_currency="AED",
        target_currency="INR",
        debtor_account="AE070331234567890123456",
        creditor_account="merchant@okicici",
        is_customer_initiated=False,
        current_epoch=night_epoch,
    )
    assert quiet_deferred["recovery_status"] == "DEFERRED_QUIET_HOURS"
    assert quiet_deferred["trai_compliance"]["quiet_hours_active"] is True
    assert quiet_deferred["trai_compliance"]["outreach_deferred"] is True
    assert quiet_deferred["trai_compliance"]["next_active_window_epoch"] > night_epoch

    # 5. TRAI Quiet Hours (23:30 IST) with customer_initiated=True -> allowed
    quiet_cust = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_NIPL_AE",
        amount=100.0,
        source_currency="AED",
        target_currency="INR",
        debtor_account="AE070331234567890123456",
        creditor_account="merchant@okicici",
        is_customer_initiated=True,
        current_epoch=night_epoch,
    )
    assert quiet_cust["trai_compliance"]["quiet_hours_active"] is True
    assert quiet_cust["trai_compliance"]["outreach_deferred"] is False
    assert quiet_cust["trai_compliance"]["action"] == "ALLOWED_CUSTOMER_INITIATED"

    # 6. Exhausting all rails -> FAILOVER_EXHAUSTED_ESCALATED
    all_down = fx_arbitrage_engine.orchestrate_cross_border_a2a_recovery(
        corridor_id="UPI_PAYNOW_SG",
        amount=100.0,
        source_currency="SGD",
        target_currency="INR",
        debtor_account="+6591234567",
        creditor_account="merchant@okicici",
        degraded_rails=[r["rail_id"] for r in CROSS_BORDER_A2A_CORRIDORS["UPI_PAYNOW_SG"]["failover_rails"]],
        current_epoch=day_epoch,
    )
    assert all_down["selected_rail"] is None
    assert all_down["recovery_status"] == "FAILOVER_EXHAUSTED_ESCALATED"


# ---------------------------------------------------------------------------
# 7. FastAPI Route Tests (Auth, 422 Validation, Idempotency, Audit)
# ---------------------------------------------------------------------------

def test_cross_border_corridors_endpoint():
    resp = client.get("/api/v1/gateways/cross-border/corridors")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["trace_id"]
    data = body["data"]
    assert data["total_corridors"] == 2
    assert "UPI_PAYNOW_SG" in data["corridors"]
    assert "UPI_NIPL_AE" in data["corridors"]
    assert data["is_live_bank_rail"] is False


def test_cross_border_recover_route_safe_demo_and_strict_auth(monkeypatch):
    day_epoch = _ist_epoch(2026, 12, 1, 13, 0)
    valid_payload = {
        "corridor_id": "UPI_PAYNOW_SG",
        "amount": 120.0,
        "source_currency": "SGD",
        "target_currency": "INR",
        "debtor_account": "+6591234567",
        "creditor_account": "acme.exports@okicici",
        "payment_id": "pay_route_sg_101",
        "current_epoch": day_epoch,
    }

    # 1. Default SAFE_DEMO_MODE=True permits unauthenticated sandbox call with is_live_bank_rail=False
    monkeypatch.setattr(settings, "SAFE_DEMO_MODE", True)
    r_demo = client.post("/api/v1/gateways/cross-border/recover", json=valid_payload)
    assert r_demo.status_code == 200
    demo_body = r_demo.json()
    assert demo_body["success"] is True
    assert demo_body["auth_mode"] == "DEMO_MODE"
    assert demo_body["data"]["is_live_bank_rail"] is False
    assert demo_body["data"]["pacs_008"]["Document"]["FIToFICstmrCdtTrf"]["GrpHdr"]["SttlmInf"]["SttlmMtd"] == "CLRG"

    # 2. Under SAFE_DEMO_MODE=False, auth is strictly fail-closed for Role::SRE_Admin
    monkeypatch.setattr(settings, "SAFE_DEMO_MODE", False)
    monkeypatch.setattr(settings, "MERCHANT_TENANT_KEYS", {"tenant_only_secret_123456": "merchant_t1"})

    r_unauth = client.post("/api/v1/gateways/cross-border/recover", json=valid_payload)
    assert r_unauth.status_code == 401

    r_wrong = client.post(
        "/api/v1/gateways/cross-border/recover",
        json=valid_payload,
        headers={"X-API-Key": "invalid-key-000"},
    )
    assert r_wrong.status_code == 403

    r_tenant = client.post(
        "/api/v1/gateways/cross-border/recover",
        json=valid_payload,
        headers={"X-API-Key": "tenant_only_secret_123456"},
    )
    assert r_tenant.status_code == 403

    r_sre = client.post(
        "/api/v1/gateways/cross-border/recover",
        json={
            "corridor_id": "UPI_NIPL_AE",
            "amount": 350.0,
            "source_currency": "AED",
            "target_currency": "INR",
            "debtor_account": "AE070331234567890123456",
            "creditor_account": "merchant.in@ybl",
            "failed_rail": "UPI_NIPL_AE_DIRECT",
            "current_epoch": day_epoch,
        },
        headers={"Authorization": f"Bearer {settings.API_AUTH_KEY}"},
    )
    assert r_sre.status_code == 200
    sre_body = r_sre.json()
    assert sre_body["auth_mode"] == "PRODUCTION"
    assert sre_body["actor"] == "Role::SRE_Admin"
    assert sre_body["data"]["is_live_bank_rail"] is False
    assert sre_body["data"]["failover_triggered"] is True
    assert sre_body["data"]["selected_rail"]["rail_id"] == "UAE_IPI_LOCAL_VAN"


@pytest.mark.parametrize(
    "bad_payload",
    [
        {
            "corridor_id": "SWIFT_UNKNOWN",
            "amount": 100.0,
            "source_currency": "USD",
            "target_currency": "INR",
            "debtor_account": "+6591234567",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_PAYNOW_SG",
            "amount": -25.0,
            "source_currency": "SGD",
            "target_currency": "INR",
            "debtor_account": "+6591234567",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_PAYNOW_SG",
            "amount": 0.0,
            "source_currency": "SGD",
            "target_currency": "INR",
            "debtor_account": "+6591234567",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_PAYNOW_SG",
            "amount": 100.0,
            "source_currency": "AED",
            "target_currency": "INR",
            "debtor_account": "+6591234567",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_PAYNOW_SG",
            "amount": 100.0,
            "source_currency": "SGD",
            "target_currency": "INR",
            "debtor_account": "S1234567Z",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_NIPL_AE",
            "amount": 100.0,
            "source_currency": "AED",
            "target_currency": "INR",
            "debtor_account": "AE080331234567890123456",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_NIPL_AE",
            "amount": 100.0,
            "source_currency": "AED",
            "target_currency": "INR",
            "debtor_account": "+97141234567",
            "creditor_account": "merchant@okicici",
        },
        {
            "corridor_id": "UPI_NIPL_AE",
            "amount": 100.0,
            "source_currency": "AED",
            "target_currency": "INR",
            "debtor_account": "not-an-email@gmail.com",
            "creditor_account": "AE070331234567890123456",
        },
    ],
)
def test_cross_border_recover_returns_422_on_invalid_input(bad_payload):
    resp = client.post("/api/v1/gateways/cross-border/recover", json=bad_payload)
    assert resp.status_code == 422


def test_cross_border_recover_cas_idempotency_and_audit_integrity():
    idem_key = f"xb_idem_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    payload = {
        "corridor_id": "UPI_NIPL_AE",
        "amount": 150.0,
        "source_currency": "AED",
        "target_currency": "INR",
        "debtor_account": "AE070331234567890123456",
        "creditor_account": "audit.merchant@okicici",
        "idempotency_key": idem_key,
    }
    r1 = client.post("/api/v1/gateways/cross-border/recover", json=payload)
    assert r1.status_code == 200
    assert r1.json()["data"]["audit_event_id"]

    # Replay with same idempotency_key must be blocked with HTTP 409
    r2 = client.post("/api/v1/gateways/cross-border/recover", json=payload)
    assert r2.status_code == 409

    # Audit ledger integrity remains intact and raw IBAN is masked
    r_verify = client.get("/api/v1/audit/verify")
    assert r_verify.status_code == 200
    assert r_verify.json()["data"]["valid"] is True

    r_events = client.get("/api/v1/audit/events?limit=20", headers={"X-API-Key": settings.API_AUTH_KEY})
    assert r_events.status_code == 200
    matched = [e for e in r_events.json()["data"]["events"] if e["event_id"] == r1.json()["data"]["audit_event_id"]]
    assert len(matched) == 1
    assert "AE070331234567890123456" not in str(matched[0]["decision"])
    assert matched[0]["decision"]["debtor_masked"].startswith("AE07")


def test_cross_border_recover_route_trai_quiet_hours_and_inr_outbound():
    night_epoch = _ist_epoch(2026, 12, 1, 22, 15)  # 22:15 IST (quiet hours)
    r_deferred = client.post(
        "/api/v1/gateways/cross-border/recover",
        json={
            "corridor_id": "UPI_PAYNOW_SG",
            "amount": 6530.0,
            "source_currency": "INR",
            "target_currency": "SGD",
            "debtor_account": "rahul.sharma@okaxis",
            "creditor_account": "T08LL1234A",
            "is_customer_initiated": False,
            "current_epoch": night_epoch,
        },
    )
    assert r_deferred.status_code == 200
    d = r_deferred.json()["data"]
    assert d["recovery_status"] == "DEFERRED_QUIET_HOURS"
    assert d["trai_compliance"]["outreach_deferred"] is True
    assert d["fx_conversion"]["settlement_amount"] == 100.0
    assert d["is_live_bank_rail"] is False

    r_cust = client.post(
        "/api/v1/gateways/cross-border/recover",
        json={
            "corridor_id": "UPI_NIPL_AE",
            "amount": 2365.0,
            "source_currency": "INR",
            "target_currency": "AED",
            "debtor_account": "rahul.sharma@okaxis",
            "creditor_account": "+971501234567",
            "is_customer_initiated": True,
            "current_epoch": night_epoch,
        },
    )
    assert r_cust.status_code == 200
    c = r_cust.json()["data"]
    assert c["trai_compliance"]["outreach_deferred"] is False
    assert c["trai_compliance"]["action"] == "ALLOWED_CUSTOMER_INITIATED"
    assert c["fx_conversion"]["settlement_amount"] == 100.0
    assert c["is_live_bank_rail"] is False
