"""
OmniRevive-OS :: Phase 2 Post-Quantum Merkle Audit Signatures Test Suite
========================================================================
Tests genuine FIPS-205-style WOTS+ (w=16, SHA-256 chains + checksum + ADRS tweaks),
XMSS-style Merkle authentication-path verification, Ed25519 hybrid co-signature,
merkle_proof & audit_store integration, zero ResourceWarning SQLite hygiene,
and FastAPI route authorization + tamper rejection.
"""

import base64
import copy
import gc
import hashlib
import time
import warnings
from contextlib import closing
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.audit_store import CryptographicAuditLedger, audit_store
from backend.app.config import Settings, settings
from backend.app.main import app, create_app
from backend.app.merkle_proof import (
    CompactMerkleTree,
    build_merkle_root_snapshot,
    sign_merkle_root_snapshot,
    verify_signed_merkle_root_offline,
    verify_signed_merkle_root_snapshot,
)
from backend.app.pqc_merkle import (
    ADRS,
    ADRS_TREE,
    ADRS_WOTS_HASH,
    ADRS_WOTS_PK,
    ADRS_WOTS_PRF,
    PQC_MERKLE_SCHEME,
    WOTS_LEN1,
    WOTS_LEN2,
    HybridPQCMerkleSigner,
    PQCMerkleKeyring,
    WOTSKeyExhaustedError,
    base_w16,
    compute_wots_checksum,
    verify_hybrid_pqc_merkle_signature,
    wots_chain,
    wots_pk_from_sig,
    wots_pk_gen,
    wots_sign_digest,
)
from backend.app.security import close_all_db_connections


def _flip_one_bit_hex(hex_str: str, byte_index: int = 0, bit_mask: int = 0x01) -> str:
    raw = bytearray.fromhex(hex_str)
    raw[byte_index] ^= bit_mask
    return raw.hex()


def _flip_one_bit_b64(b64_str: str, byte_index: int = 0, bit_mask: int = 0x01) -> str:
    raw = bytearray(base64.b64decode(b64_str.encode("ascii"), validate=True))
    raw[byte_index] ^= bit_mask
    return base64.b64encode(bytes(raw)).decode("ascii")


def _flip_one_bit_utf8_char(text: str, idx: int = 0) -> str:
    chars = list(text)
    chars[idx] = chr(ord(chars[idx]) ^ 0x01)
    return "".join(chars)


def test_wots_plus_primitives_adrs_and_checksum_security():
    """Verify FIPS-205 ADRS domain separation, base-16 checksum bounds, and chain-advance forgery resistance."""
    a_prf = ADRS(layer_address=0, tree_address=7, type=ADRS_WOTS_PRF, key_pair_address=2, chain_address=5, hash_address=0)
    a_hash = ADRS(layer_address=0, tree_address=7, type=ADRS_WOTS_HASH, key_pair_address=2, chain_address=5, hash_address=0)
    a_pk = ADRS(layer_address=0, tree_address=7, type=ADRS_WOTS_PK, key_pair_address=2)
    a_tree = ADRS(layer_address=0, tree_address=7, type=ADRS_TREE, tree_height=1, tree_index=3)

    encoded = [a_prf.to_bytes(), a_hash.to_bytes(), a_pk.to_bytes(), a_tree.to_bytes()]
    assert all(len(b) == 32 for b in encoded)
    assert len(set(encoded)) == 4

    # Checksum boundary tests: all 0xFF nibbles -> csum=0; all 0x00 nibbles -> csum=64*15=960
    assert compute_wots_checksum([15] * WOTS_LEN1) == (0, [0, 0, 0])
    assert compute_wots_checksum([0] * WOTS_LEN1) == (960, [3, 12, 0])

    sk_seed = hashlib.sha256(b"test_sk_seed").digest()
    pk_seed = hashlib.sha256(b"test_pk_seed").digest()
    adrs = ADRS(layer_address=0, tree_address=1, key_pair_address=3)

    true_pk = wots_pk_gen(sk_seed, pk_seed, adrs)
    digest = bytearray(hashlib.sha256(b"audit_root_payload").digest())
    # Force first nibble < 15 so an attacker could try advancing chain 0 by +1 step
    digest[0] = (digest[0] & 0x0F) | 0x20  # high nibble == 2
    sig = wots_sign_digest(bytes(digest), sk_seed, pk_seed, adrs)

    recovered_pk, csum, csum_digits = wots_pk_from_sig(
        bytes(digest),
        sig["wots_chains"],
        sig["checksum_chains"],
        pk_seed,
        adrs,
        claimed_checksum=sig["checksum"],
        claimed_checksum_digits=sig["checksum_digits"],
    )
    assert recovered_pk == true_pk
    assert csum == sig["checksum"]
    assert csum_digits == sig["checksum_digits"]

    # Forgery attempt: attacker advances chain 0 from step 2 -> 3 for forged digest with nibble 3
    forged_digest = bytearray(digest)
    forged_digest[0] = (forged_digest[0] & 0x0F) | 0x30
    forged_msg_digits = base_w16(bytes(forged_digest), WOTS_LEN1)
    forged_csum, forged_csum_digits = compute_wots_checksum(forged_msg_digits)
    forged_wots_chains = list(sig["wots_chains"])
    forged_wots_chains[0] = wots_chain(
        bytes.fromhex(forged_wots_chains[0]),
        start_index=2,
        steps=1,
        pk_seed=pk_seed,
        adrs=adrs.copy(chain_address=0),
    ).hex()

    # Without adjusting checksum, claimed checksum rejects immediately
    with pytest.raises(ValueError, match="checksum mismatch"):
        wots_pk_from_sig(
            bytes(forged_digest),
            forged_wots_chains,
            sig["checksum_chains"],
            pk_seed,
            adrs,
            claimed_checksum=sig["checksum"],
        )

    # Even if attacker updates claimed checksum metadata, unchanged checksum_chains fail PK reconstruction!
    forged_pk, _, _ = wots_pk_from_sig(
        bytes(forged_digest),
        forged_wots_chains,
        sig["checksum_chains"],
        pk_seed,
        adrs,
        claimed_checksum=forged_csum,
        claimed_checksum_digits=forged_csum_digits,
    )
    assert forged_pk != true_pk


def test_hybrid_pqc_merkle_roundtrip_and_ots_exhaustion_rotation():
    """Verify roundtrip sign/verify, OTS leaf exhaustion protection, and keyring epoch rotation."""
    signer = HybridPQCMerkleSigner(tree_height=2, master_seed=b"deterministic-master-seed-32byte")
    assert signer.remaining_signatures == 4

    leaves = [
        "evt_1|pay_1|ALLOWED",
        "evt_2|pay_2|ESCALATED",
        "evt_3|pay_3|EXECUTED",
    ]
    tree = CompactMerkleTree(leaves)
    bundle = tree.sign_root_snapshot(signer=signer, metadata={"merchant_id": "m_test"})

    assert bundle["scheme"] == PQC_MERKLE_SCHEME
    assert bundle["merkle_root"] == tree.root_hash
    assert len(bundle["pqc_signature"]["wots_chains"]) == WOTS_LEN1
    assert len(bundle["pqc_signature"]["checksum_chains"]) == WOTS_LEN2
    assert len(bundle["pqc_signature"]["auth_path"]) == 2
    assert bundle["pqc_signature"]["leaf_index"] == 0

    res = verify_signed_merkle_root_snapshot(bundle, trusted_public_key=signer.public_key_dict())
    assert res["valid"] is True
    assert res["wots_valid"] is True
    assert res["checksum_valid"] is True
    assert res["merkle_auth_valid"] is True
    assert res["ed25519_valid"] is True
    assert res["trusted_key_matched"] is True
    assert res["tampering_detected"] is False

    ok_tuple, msg = verify_signed_merkle_root_offline(bundle)
    assert ok_tuple is True
    assert tree.root_hash[:16] in msg

    # Arbitrary bytes and string message signing
    str_bundle = signer.sign_message("audit-checkpoint-str", merkle_root=tree.root_hash)
    bytes_bundle = signer.sign_message(b"\x00\x01\xffaudit-checkpoint-bytes", merkle_root=tree.root_hash)
    dict_bundle = signer.sign_message({"merkle_root": tree.root_hash, "seq": 99})
    assert verify_hybrid_pqc_merkle_signature(str_bundle)["valid"] is True
    assert verify_hybrid_pqc_merkle_signature(bytes_bundle)["valid"] is True
    assert verify_hybrid_pqc_merkle_signature(dict_bundle)["valid"] is True

    # All 4 leaves consumed -> next signature must refuse leaf reuse
    assert signer.remaining_signatures == 0
    with pytest.raises(WOTSKeyExhaustedError):
        signer.sign_message("overflow")

    # PQCMerkleKeyring rotates seamlessly across epochs while retaining earlier public keys
    keyring = PQCMerkleKeyring(tree_height=2)
    bundles = []
    for i in range(6):
        snap = build_merkle_root_snapshot(
            [{"sequence_id": i + 1, "event_id": f"e_{i}", "current_hash": f"{i:064x}"}],
            snapshot_timestamp=1700000000.0 + i,
        )
        bundles.append(keyring.sign_snapshot(snap))
    assert bundles[0]["key_id"] != bundles[4]["key_id"]
    for b in bundles:
        trusted_pk = keyring.get_trusted_public_key(b["key_id"])
        assert trusted_pk is not None
        assert verify_hybrid_pqc_merkle_signature(b, trusted_public_key=trusted_pk)["valid"] is True


def test_one_bit_tamper_rejection_in_every_field():
    """Verify cryptographic rejection for a 1-bit tamper in EVERY field of the signed bundle."""
    signer = HybridPQCMerkleSigner(tree_height=3)
    snapshot = {
        "schema_version": "audit-merkle-snapshot-v1",
        "merkle_root": hashlib.sha256(b"audit_root_value").hexdigest(),
        "tree_size": 4,
        "total_events": 4,
        "latest_sequence_id": 4,
        "latest_head_hash": hashlib.sha256(b"head_event").hexdigest(),
        "merchant_id": "merch_tamper_test",
        "ledger_valid": True,
        "snapshot_timestamp": 1733046000.5,
    }
    valid_bundle = signer.sign_merkle_snapshot(snapshot)
    trusted_pk = signer.public_key_dict()
    assert verify_hybrid_pqc_merkle_signature(valid_bundle, trusted_public_key=trusted_pk)["valid"] is True

    # 1. Message / Snapshot fields (1-bit tamper in snapshot contents)
    t_snap_root = copy.deepcopy(valid_bundle)
    t_snap_root["snapshot"]["merkle_root"] = _flip_one_bit_hex(t_snap_root["snapshot"]["merkle_root"])
    assert verify_hybrid_pqc_merkle_signature(t_snap_root)["valid"] is False

    # Even if attacker updates top-level merkle_root to match tampered snapshot root
    t_both_roots = copy.deepcopy(t_snap_root)
    t_both_roots["merkle_root"] = t_both_roots["snapshot"]["merkle_root"]
    res_both = verify_hybrid_pqc_merkle_signature(t_both_roots)
    assert res_both["valid"] is False
    assert res_both["wots_valid"] is False
    assert res_both["ed25519_valid"] is False

    # Top-level merkle_root alone tampered
    t_top_root = copy.deepcopy(valid_bundle)
    t_top_root["merkle_root"] = _flip_one_bit_hex(t_top_root["merkle_root"])
    assert verify_hybrid_pqc_merkle_signature(t_top_root)["valid"] is False

    # Snapshot head hash / count / timestamp tampered by 1 bit
    t_head = copy.deepcopy(valid_bundle)
    t_head["snapshot"]["latest_head_hash"] = _flip_one_bit_hex(t_head["snapshot"]["latest_head_hash"])
    assert verify_hybrid_pqc_merkle_signature(t_head)["valid"] is False

    t_count = copy.deepcopy(valid_bundle)
    t_count["snapshot"]["total_events"] ^= 1
    assert verify_hybrid_pqc_merkle_signature(t_count)["valid"] is False

    # 1-bit tamper in raw string / bytes messages
    str_bundle = signer.sign_message("immutable-audit-msg", merkle_root=snapshot["merkle_root"])
    t_str = copy.deepcopy(str_bundle)
    t_str["message"] = _flip_one_bit_utf8_char(t_str["message"], idx=0)
    assert verify_hybrid_pqc_merkle_signature(t_str)["valid"] is False

    bytes_bundle = signer.sign_message(b"\x10\x20\x30\x40", merkle_root=snapshot["merkle_root"])
    t_bytes = copy.deepcopy(bytes_bundle)
    t_bytes["message"] = _flip_one_bit_b64(t_bytes["message"], byte_index=1)
    assert verify_hybrid_pqc_merkle_signature(t_bytes)["valid"] is False

    # 2. Message SHA-256 / Digest / Randomizer
    t_sha = copy.deepcopy(valid_bundle)
    t_sha["message_sha256"] = _flip_one_bit_hex(t_sha["message_sha256"])
    assert verify_hybrid_pqc_merkle_signature(t_sha)["valid"] is False

    t_digest = copy.deepcopy(valid_bundle)
    t_digest["pqc_signature"]["digest_hex"] = _flip_one_bit_hex(t_digest["pqc_signature"]["digest_hex"])
    assert verify_hybrid_pqc_merkle_signature(t_digest)["valid"] is False

    t_rand = copy.deepcopy(valid_bundle)
    t_rand["pqc_signature"]["randomizer_r"] = _flip_one_bit_hex(t_rand["pqc_signature"]["randomizer_r"])
    assert verify_hybrid_pqc_merkle_signature(t_rand)["valid"] is False

    # 3. WOTS+ Message Chains (first and last chain, 1-bit flip)
    for chain_idx in (0, WOTS_LEN1 - 1):
        t_chain = copy.deepcopy(valid_bundle)
        t_chain["pqc_signature"]["wots_chains"][chain_idx] = _flip_one_bit_hex(
            t_chain["pqc_signature"]["wots_chains"][chain_idx], byte_index=15, bit_mask=0x80
        )
        res_chain = verify_hybrid_pqc_merkle_signature(t_chain)
        assert res_chain["valid"] is False
        assert res_chain["wots_valid"] is False
        assert res_chain["merkle_auth_valid"] is False

    # 4. WOTS+ Checksum (integer, digits, and checksum chains)
    t_csum_int = copy.deepcopy(valid_bundle)
    t_csum_int["pqc_signature"]["checksum"] ^= 1
    res_csum_int = verify_hybrid_pqc_merkle_signature(t_csum_int)
    assert res_csum_int["valid"] is False
    assert res_csum_int["checksum_valid"] is False

    t_csum_digits = copy.deepcopy(valid_bundle)
    t_csum_digits["pqc_signature"]["checksum_digits"][-1] ^= 1
    res_csum_digits = verify_hybrid_pqc_merkle_signature(t_csum_digits)
    assert res_csum_digits["valid"] is False
    assert res_csum_digits["checksum_valid"] is False

    for c_idx in range(WOTS_LEN2):
        t_csum_chain = copy.deepcopy(valid_bundle)
        t_csum_chain["pqc_signature"]["checksum_chains"][c_idx] = _flip_one_bit_hex(
            t_csum_chain["pqc_signature"]["checksum_chains"][c_idx]
        )
        res_csum_chain = verify_hybrid_pqc_merkle_signature(t_csum_chain)
        assert res_csum_chain["valid"] is False
        assert res_csum_chain["wots_valid"] is False
        assert res_csum_chain["merkle_auth_valid"] is False

    # 5. Merkle Authentication Path (every sibling hash level + direction + leaf_index)
    for lvl in range(len(valid_bundle["pqc_signature"]["auth_path"])):
        t_auth = copy.deepcopy(valid_bundle)
        t_auth["pqc_signature"]["auth_path"][lvl]["sibling_hash"] = _flip_one_bit_hex(
            t_auth["pqc_signature"]["auth_path"][lvl]["sibling_hash"]
        )
        res_auth = verify_hybrid_pqc_merkle_signature(t_auth)
        assert res_auth["valid"] is False
        assert res_auth["merkle_auth_valid"] is False
        assert res_auth["wots_valid"] is False

    t_dir = copy.deepcopy(valid_bundle)
    cur_dir = t_dir["pqc_signature"]["auth_path"][0]["direction"]
    t_dir["pqc_signature"]["auth_path"][0]["direction"] = "LEFT" if cur_dir == "RIGHT" else "RIGHT"
    assert verify_hybrid_pqc_merkle_signature(t_dir)["valid"] is False

    t_leaf_idx = copy.deepcopy(valid_bundle)
    t_leaf_idx["pqc_signature"]["leaf_index"] ^= 1
    assert verify_hybrid_pqc_merkle_signature(t_leaf_idx)["valid"] is False

    # 6. PQC Merkle Root & Public Key material
    t_pqc_root_sig = copy.deepcopy(valid_bundle)
    t_pqc_root_sig["pqc_signature"]["pqc_merkle_root"] = _flip_one_bit_hex(
        t_pqc_root_sig["pqc_signature"]["pqc_merkle_root"]
    )
    assert verify_hybrid_pqc_merkle_signature(t_pqc_root_sig)["valid"] is False

    t_pqc_root_pk = copy.deepcopy(valid_bundle)
    tampered_root = _flip_one_bit_hex(t_pqc_root_pk["public_key"]["pqc_merkle_root"])
    t_pqc_root_pk["public_key"]["pqc_merkle_root"] = tampered_root
    t_pqc_root_pk["pqc_signature"]["pqc_merkle_root"] = tampered_root
    t_pqc_root_pk["public_key"]["key_id"] = f"pqc_mk_{tampered_root[:16]}"
    t_pqc_root_pk["key_id"] = f"pqc_mk_{tampered_root[:16]}"
    assert verify_hybrid_pqc_merkle_signature(t_pqc_root_pk)["valid"] is False

    t_pk_seed = copy.deepcopy(valid_bundle)
    t_pk_seed["public_key"]["pk_seed"] = _flip_one_bit_hex(t_pk_seed["public_key"]["pk_seed"])
    assert verify_hybrid_pqc_merkle_signature(t_pk_seed)["valid"] is False

    # 7. Ed25519 Signature & Ed25519 Public Key (1-bit tamper + canonical padding check)
    t_ed_sig = copy.deepcopy(valid_bundle)
    t_ed_sig["ed25519_signature"]["signature_b64"] = _flip_one_bit_b64(
        t_ed_sig["ed25519_signature"]["signature_b64"], byte_index=31, bit_mask=0x40
    )
    res_ed = verify_hybrid_pqc_merkle_signature(t_ed_sig)
    assert res_ed["valid"] is False
    assert res_ed["ed25519_valid"] is False
    assert res_ed["wots_valid"] is True  # WOTS+ alone stayed intact, hybrid rejected Ed25519

    # Non-canonical base64 trailing padding bit flip on Ed25519 signature
    t_ed_pad = copy.deepcopy(valid_bundle)
    sig_b64 = t_ed_pad["ed25519_signature"]["signature_b64"]
    last_data_char = sig_b64[-3]
    b64_alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    flipped_char = b64_alphabet[(b64_alphabet.index(last_data_char) ^ 1)]
    t_ed_pad["ed25519_signature"]["signature_b64"] = sig_b64[:-3] + flipped_char + "=="
    assert verify_hybrid_pqc_merkle_signature(t_ed_pad)["valid"] is False

    t_ed_pk = copy.deepcopy(valid_bundle)
    t_ed_pk["public_key"]["ed25519_public_key_b64"] = _flip_one_bit_b64(
        t_ed_pk["public_key"]["ed25519_public_key_b64"]
    )
    assert verify_hybrid_pqc_merkle_signature(t_ed_pk)["valid"] is False

    # 8. Wrong trusted public key pinning
    rogue_signer = HybridPQCMerkleSigner(tree_height=3)
    res_untrusted = verify_hybrid_pqc_merkle_signature(
        valid_bundle, trusted_public_key=rogue_signer.public_key_dict()
    )
    assert res_untrusted["valid"] is False
    assert res_untrusted["trusted_key_matched"] is False


def test_audit_store_signed_merkle_root_and_zero_resource_warnings(tmp_path):
    """Verify CryptographicAuditLedger Merkle root signing, key pinning, DB tamper reflection, and zero ResourceWarnings."""
    db_file = str(tmp_path / "phase2_audit_store.db")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)

        ledger = CryptographicAuditLedger(db_path=db_file)
        # Empty genesis signed snapshot
        genesis_signed = ledger.get_signed_merkle_root()
        assert genesis_signed["snapshot"]["total_events"] == 0
        assert genesis_signed["snapshot"]["ledger_valid"] is True
        assert ledger.verify_signed_merkle_root(genesis_signed, pin_to_ledger_keys=True)["valid"] is True

        # Append events and check snapshot evolves deterministically
        for i in range(3):
            ledger.record_event(
                trace_id=f"tr_pqc_{i}",
                merchant_id="merch_pqc_1",
                payment_id=f"pay_pqc_{i}",
                event_type="payment.recovered",
                failure_class="TRANSIENT_GATEWAY",
                decision={"attempt": i + 1},
                policy_verdict="ALLOWED",
                action_taken="RETRY_SUCCEEDED",
            )

        signed_1 = ledger.get_signed_merkle_root()
        signed_2 = ledger.get_signed_merkle_root()
        assert signed_1["snapshot"]["total_events"] == 3
        assert signed_1["snapshot"]["merkle_root"] == signed_2["snapshot"]["merkle_root"]
        assert signed_1["snapshot"]["merkle_root"] != genesis_signed["snapshot"]["merkle_root"]
        assert signed_1["pqc_signature"]["leaf_index"] != signed_2["pqc_signature"]["leaf_index"]

        assert ledger.verify_signed_merkle_root(signed_1, pin_to_ledger_keys=True)["valid"] is True
        assert ledger.verify_signed_merkle_root(signed_2, pin_to_ledger_keys=True)["valid"] is True

        # Rogue external key rejected when pinned to ledger keys
        rogue_signer = HybridPQCMerkleSigner(tree_height=2)
        rogue_bundle = rogue_signer.sign_merkle_snapshot(signed_1["snapshot"])
        assert ledger.verify_signed_merkle_root(rogue_bundle, pin_to_ledger_keys=False)["valid"] is True
        rogue_pinned = ledger.verify_signed_merkle_root(rogue_bundle, pin_to_ledger_keys=True)
        assert rogue_pinned["valid"] is False
        assert rogue_pinned["trusted_key_matched"] is False

        # Trigger automatic epoch rotation (> 16 signatures in default tree_height=4)
        rotated_bundles = [ledger.get_signed_merkle_root() for _ in range(16)]
        assert rotated_bundles[-1]["key_id"] != signed_1["key_id"]
        assert ledger.verify_signed_merkle_root(rotated_bundles[-1], pin_to_ledger_keys=True)["valid"] is True
        # Earlier epoch key remains retained and verifiable
        assert ledger.verify_signed_merkle_root(signed_1, pin_to_ledger_keys=True)["valid"] is True

        # Direct SQLite tampering marks snapshot ledger_valid=False (and closes temp conn cleanly)
        with closing(sqlite3.connect(db_file)) as raw_conn:
            with raw_conn:
                raw_conn.execute(
                    "UPDATE audit_chain_ledger SET action_taken = 'TAMPERED' WHERE sequence_id = 2"
                )
        tampered_db_snap = ledger.get_signed_merkle_root()
        assert tampered_db_snap["snapshot"]["ledger_valid"] is False
        assert ledger.verify_signed_merkle_root(tampered_db_snap, pin_to_ledger_keys=True)["valid"] is True

        close_all_db_connections()
        gc.collect()

    assert [w for w in caught if issubclass(w.category, ResourceWarning)] == []


def test_audit_signed_merkle_root_routes_auth_and_tamper_rejection(monkeypatch):
    """Verify GET /merkle-root/signed auth + tenant isolation and POST /merkle-root/verify rejection."""
    # Ensure routes remain mounted even in strict production profile
    strict_app = create_app(Settings(SAFE_DEMO_MODE=False))
    assert "/api/v1/audit/merkle-root/signed" in strict_app.openapi()["paths"]
    assert "/api/v1/audit/merkle-root/verify" in strict_app.openapi()["paths"]

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        with TestClient(app) as client:
            audit_store.record_event(
                trace_id="tr_route_alpha",
                merchant_id="merch_route_alpha",
                payment_id="pay_route_alpha",
                event_type="payment.recovered",
                failure_class="TRANSIENT_GATEWAY",
                decision={"route": True},
                policy_verdict="ALLOWED",
                action_taken="ROUTE_TEST",
            )

            # 0. SAFE_DEMO_MODE=True is not a credential: the snapshot covers every
            #    tenant's rows, so an unauthenticated caller gets the sandbox
            #    snapshot and never this merchant's unstamped row.
            r_demo = client.get("/api/v1/audit/merkle-root/signed")
            assert r_demo.status_code == 200
            assert "pay_route_alpha" not in r_demo.text

            # Enforce strict auth
            monkeypatch.setattr(settings, "SAFE_DEMO_MODE", False)
            monkeypatch.setattr(
                settings,
                "MERCHANT_TENANT_KEYS",
                {"key_alpha_pqc": "merch_route_alpha"},
            )

            # 1. Unauthenticated -> the sandbox snapshot, never this merchant's row
            r_unauth = client.get("/api/v1/audit/merkle-root/signed")
            assert r_unauth.status_code == 200
            assert "pay_route_alpha" not in r_unauth.text

            # 2. Invalid key -> 403
            r_bad_key = client.get(
                "/api/v1/audit/merkle-root/signed",
                headers={"X-API-Key": "forged_invalid_key"},
            )
            assert r_bad_key.status_code == 403

            # 3. Tenant key cross-tenant attempt -> 403
            r_cross = client.get(
                "/api/v1/audit/merkle-root/signed?merchant_id=merch_route_beta",
                headers={"X-API-Key": "key_alpha_pqc"},
            )
            assert r_cross.status_code == 403

            # 4. Tenant key for own tenant -> 200 scoped snapshot
            r_tenant = client.get(
                "/api/v1/audit/merkle-root/signed?merchant_id=merch_route_alpha",
                headers={"X-API-Key": "key_alpha_pqc"},
            )
            assert r_tenant.status_code == 200
            tenant_body = r_tenant.json()
            assert tenant_body["success"] is True
            assert tenant_body["data"]["snapshot"]["merchant_id"] == "merch_route_alpha"
            assert tenant_body["trace_id"]

            # 5. Finance Officer (API_AUTH_KEY) & CFO (CFO_AUTH_KEY) -> 200
            r_fo = client.get(
                "/api/v1/audit/merkle-root/signed",
                headers={"X-API-Key": settings.API_AUTH_KEY},
            )
            assert r_fo.status_code == 200
            signed_data = r_fo.json()["data"]

            r_cfo = client.get(
                "/api/v1/audit/merkle-root/signed",
                headers={"Authorization": f"Bearer {settings.CFO_AUTH_KEY}"},
            )
            assert r_cfo.status_code == 200

            # 6. Roundtrip verification via POST /api/v1/audit/merkle-root/verify (direct & wrapped)
            r_verify = client.post("/api/v1/audit/merkle-root/verify", json=signed_data)
            assert r_verify.status_code == 200
            v_data = r_verify.json()["data"]
            assert v_data["valid"] is True
            assert v_data["tampering_detected"] is False

            r_verify_pinned = client.post(
                "/api/v1/audit/merkle-root/verify",
                json={"signed_snapshot": signed_data, "pin_to_ledger": True},
            )
            assert r_verify_pinned.status_code == 200
            assert r_verify_pinned.json()["data"]["valid"] is True

            # 7. Reject tampered bundles via POST /api/v1/audit/merkle-root/verify
            tampered_cases = []

            c1 = copy.deepcopy(signed_data)
            c1["snapshot"]["merkle_root"] = _flip_one_bit_hex(c1["snapshot"]["merkle_root"])
            c1["merkle_root"] = c1["snapshot"]["merkle_root"]
            tampered_cases.append(c1)

            c2 = copy.deepcopy(signed_data)
            c2["pqc_signature"]["wots_chains"][0] = _flip_one_bit_hex(c2["pqc_signature"]["wots_chains"][0])
            tampered_cases.append(c2)

            c3 = copy.deepcopy(signed_data)
            c3["pqc_signature"]["checksum"] ^= 1
            tampered_cases.append(c3)

            c4 = copy.deepcopy(signed_data)
            c4["pqc_signature"]["checksum_chains"][0] = _flip_one_bit_hex(c4["pqc_signature"]["checksum_chains"][0])
            tampered_cases.append(c4)

            c5 = copy.deepcopy(signed_data)
            c5["pqc_signature"]["auth_path"][0]["sibling_hash"] = _flip_one_bit_hex(
                c5["pqc_signature"]["auth_path"][0]["sibling_hash"]
            )
            tampered_cases.append(c5)

            c6 = copy.deepcopy(signed_data)
            c6["ed25519_signature"]["signature_b64"] = _flip_one_bit_b64(
                c6["ed25519_signature"]["signature_b64"]
            )
            tampered_cases.append(c6)

            for case in tampered_cases:
                r_bad = client.post("/api/v1/audit/merkle-root/verify", json=case)
                assert r_bad.status_code == 200
                bad_data = r_bad.json()["data"]
                assert bad_data["valid"] is False
                assert bad_data["tampering_detected"] is True

            # Rogue self-signed payload rejected when pin_to_ledger=True
            rogue = HybridPQCMerkleSigner(tree_height=2).sign_merkle_snapshot(signed_data["snapshot"])
            r_rogue = client.post(
                "/api/v1/audit/merkle-root/verify",
                json={"signed_snapshot": rogue, "pin_to_ledger": True},
            )
            assert r_rogue.status_code == 200
            assert r_rogue.json()["data"]["valid"] is False

        gc.collect()

    assert [w for w in caught if issubclass(w.category, ResourceWarning)] == []
