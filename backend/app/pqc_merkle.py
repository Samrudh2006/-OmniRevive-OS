"""
OmniRevive-OS :: Phase 2 Post-Quantum Merkle Audit Signatures (FIPS-205 WOTS+ + Hybrid Ed25519)
================================================================================================
Implements genuine post-quantum hash-based signatures for audit Merkle root snapshots:
1. NIST FIPS-205-style WOTS+ (Winternitz One-Time Signature Plus):
   - Parameter set: SHA-256 (n = 32 bytes), w = 16 (log2(w) = 4), len1 = 64, len2 = 3, len = 67.
   - Domain-separated 32-byte ADRS tweaks (layer, tree, type, key_pair, chain, hash_step)
     with PK.seed SHA-256 block alignment (FIPS-205 Section 11.2 style).
   - Mandatory Winternitz base-16 checksum chains preventing chain-advancement forgeries.
2. XMSS-style Binary Merkle Authentication Tree over 2^h WOTS+ one-time public keys:
   - Leaf compression T_l(PK.seed, ADRS_WOTS_PK, pk_0 || ... || pk_66).
   - Domain-separated internal node hashing H(PK.seed, ADRS_TREE, left || right).
   - Monotonic one-time leaf tracking with automatic epoch rotation in PQCMerkleKeyring.
3. Classical Hybrid Co-Signature (Ed25519 via cryptography.hazmat):
   - Binds canonical snapshot digest, audit Merkle root, PQC Merkle root, PK.seed,
     leaf_index, and randomizer R into an Ed25519 signature for defense-in-depth.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

logger = logging.getLogger("OmniRevive.PQC.Merkle")

# ---------------------------------------------------------------------------
# FIPS-205 WOTS+ & Merkle Parameters (SHA-256, n=32, w=16)
# ---------------------------------------------------------------------------
PQC_MERKLE_SCHEME = "FIPS205-WOTS+-SHA256-MERKLE-ED25519-HYBRID-V1"
PQC_ALGORITHM_NAME = "FIPS205-WOTS+-SHA256-MERKLE"
HASH_LEN = 32
WOTS_W = 16
WOTS_LOG_W = 4
WOTS_LEN1 = 64  # ceil(8 * 32 / 4)
WOTS_LEN2 = 3   # floor(log_16(64 * 15)) + 1
WOTS_LEN = WOTS_LEN1 + WOTS_LEN2  # 67 chains total
DEFAULT_TREE_HEIGHT = 4  # 16 OTS leaves per Merkle tree epoch
MAX_TREE_HEIGHT = 10

# FIPS-205 Section 4.2 ADRS type codes
ADRS_WOTS_HASH = 0
ADRS_WOTS_PK = 1
ADRS_TREE = 2
ADRS_WOTS_PRF = 5

# Explicit domain separation tags
_TAG_PRF_WOTS = b"PRF_WOTS\x00"
_TAG_WOTS_F = b"WOTS_F__\x00"
_TAG_WOTS_TL = b"WOTS_TL_\x00"
_TAG_MERKLE_H = b"MERKLE_H\x00"
_TAG_PRF_MSG = b"FIPS205-PRF-MSG\x00"
_TAG_H_MSG = b"OMNIREVIVE-PQC-MERKLE-SNAPSHOT-V1\x00"
_TAG_HYBRID_ED25519 = b"OMNIREVIVE-HYBRID-ED25519-ROOT-V1\x00"
_HYBRID_ED25519_DOMAIN_NAME = "OMNIREVIVE-HYBRID-ED25519-ROOT-V1"

_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


class WOTSKeyExhaustedError(RuntimeError):
    """Raised when all 2^h one-time WOTS+ leaves in a Merkle tree epoch have been consumed."""


@dataclass
class ADRS:
    """FIPS-205 32-byte domain-separation address structure for WOTS+ and Merkle nodes."""

    layer_address: int = 0
    tree_address: int = 0
    type: int = ADRS_WOTS_HASH
    key_pair_address: int = 0
    chain_address: int = 0
    hash_address: int = 0
    tree_height: int = 0
    tree_index: int = 0

    def copy(self, **updates: int) -> "ADRS":
        """Returns a shallow copy of this ADRS with selected fields updated."""
        return ADRS(
            layer_address=updates.get("layer_address", self.layer_address),
            tree_address=updates.get("tree_address", self.tree_address),
            type=updates.get("type", self.type),
            key_pair_address=updates.get("key_pair_address", self.key_pair_address),
            chain_address=updates.get("chain_address", self.chain_address),
            hash_address=updates.get("hash_address", self.hash_address),
            tree_height=updates.get("tree_height", self.tree_height),
            tree_index=updates.get("tree_index", self.tree_index),
        )

    def to_bytes(self) -> bytes:
        """Encodes the ADRS into an unambiguous 32-byte big-endian representation."""
        _require_int_range(self.layer_address, 0, (1 << 32) - 1, "layer_address")
        _require_int_range(self.tree_address, 0, (1 << 96) - 1, "tree_address")
        header = (
            self.layer_address.to_bytes(4, "big")
            + self.tree_address.to_bytes(12, "big")
            + self.type.to_bytes(4, "big")
        )
        if self.type in (ADRS_WOTS_HASH, ADRS_WOTS_PRF):
            _require_int_range(self.key_pair_address, 0, (1 << 32) - 1, "key_pair_address")
            _require_int_range(self.chain_address, 0, (1 << 32) - 1, "chain_address")
            _require_int_range(self.hash_address, 0, (1 << 32) - 1, "hash_address")
            tail = (
                self.key_pair_address.to_bytes(4, "big")
                + self.chain_address.to_bytes(4, "big")
                + self.hash_address.to_bytes(4, "big")
            )
        elif self.type == ADRS_WOTS_PK:
            _require_int_range(self.key_pair_address, 0, (1 << 32) - 1, "key_pair_address")
            tail = self.key_pair_address.to_bytes(4, "big") + (b"\x00" * 8)
        elif self.type == ADRS_TREE:
            _require_int_range(self.tree_height, 0, (1 << 32) - 1, "tree_height")
            _require_int_range(self.tree_index, 0, (1 << 32) - 1, "tree_index")
            tail = (
                (b"\x00" * 4)
                + self.tree_height.to_bytes(4, "big")
                + self.tree_index.to_bytes(4, "big")
            )
        else:
            raise ValueError(f"Unsupported ADRS type: {self.type}")
        return header + tail


# ---------------------------------------------------------------------------
# Internal Validation & Canonicalization Helpers
# ---------------------------------------------------------------------------

def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int_range(value: Any, low: int, high: int, label: str) -> int:
    if not _is_strict_int(value) or value < low or value > high:
        raise ValueError(f"{label} must be an integer in [{low}, {high}]")
    return value


def _decode_exact_hex(hex_str: Any, expected_bytes: int, label: str) -> bytes:
    """Strictly decodes fixed-length canonical hex without accepting whitespace."""
    if not isinstance(hex_str, str) or len(hex_str) != expected_bytes * 2:
        raise ValueError(f"{label} must be a {expected_bytes * 2}-character hex string")
    if any(ch not in _HEX_CHARS for ch in hex_str):
        raise ValueError(f"{label} contains non-hexadecimal characters")
    return bytes.fromhex(hex_str)


def _decode_strict_b64(b64_str: Any, expected_bytes: int, label: str) -> bytes:
    """Strictly decodes canonical base64, rejecting non-canonical padding bits."""
    if not isinstance(b64_str, str) or not b64_str:
        raise ValueError(f"{label} must be a non-empty base64 string")
    try:
        raw = base64.b64decode(b64_str.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError(f"{label} is not valid base64: {exc}") from exc
    if len(raw) != expected_bytes:
        raise ValueError(f"{label} decoded length must be {expected_bytes} bytes, got {len(raw)}")
    if base64.b64encode(raw).decode("ascii") != b64_str:
        raise ValueError(f"{label} has non-canonical base64 padding bits")
    return raw


def canonical_json_bytes(payload: Dict[str, Any]) -> bytes:
    """Serializes a JSON dictionary deterministically, rejecting NaN/Infinity."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# FIPS-205 Tweakable Hash Primitives (SHA-256, n=32)
# ---------------------------------------------------------------------------

def _pk_seed_block(pk_seed: bytes) -> bytes:
    if len(pk_seed) != HASH_LEN:
        raise ValueError(f"pk_seed must be {HASH_LEN} bytes")
    return pk_seed + (b"\x00" * (64 - HASH_LEN))


def tweak_prf_wots(pk_seed: bytes, sk_seed: bytes, adrs: ADRS) -> bytes:
    """Derives a secret WOTS+ chain starting value using PK.seed, SK.seed, and ADRS."""
    if len(sk_seed) != HASH_LEN:
        raise ValueError(f"sk_seed must be {HASH_LEN} bytes")
    if adrs.type != ADRS_WOTS_PRF:
        raise ValueError("tweak_prf_wots requires ADRS_WOTS_PRF")
    return hashlib.sha256(
        _pk_seed_block(pk_seed) + _TAG_PRF_WOTS + adrs.to_bytes() + sk_seed
    ).digest()


def tweak_f(pk_seed: bytes, adrs: ADRS, value: bytes) -> bytes:
    """FIPS-205 chaining function F(PK.seed, ADRS, M_1)."""
    if len(value) != HASH_LEN:
        raise ValueError(f"Chain input must be {HASH_LEN} bytes")
    if adrs.type != ADRS_WOTS_HASH:
        raise ValueError("tweak_f requires ADRS_WOTS_HASH")
    return hashlib.sha256(
        _pk_seed_block(pk_seed) + _TAG_WOTS_F + adrs.to_bytes() + value
    ).digest()


def tweak_t_l(pk_seed: bytes, adrs: ADRS, pk_elements: Sequence[bytes]) -> bytes:
    """FIPS-205 WOTS+ public key compression T_len(PK.seed, ADRS, pk_0 || ... || pk_{len-1})."""
    if adrs.type != ADRS_WOTS_PK:
        raise ValueError("tweak_t_l requires ADRS_WOTS_PK")
    if len(pk_elements) != WOTS_LEN:
        raise ValueError(f"Expected {WOTS_LEN} WOTS+ elements, got {len(pk_elements)}")
    hasher = hashlib.sha256(_pk_seed_block(pk_seed) + _TAG_WOTS_TL + adrs.to_bytes())
    for elem in pk_elements:
        if len(elem) != HASH_LEN:
            raise ValueError(f"WOTS+ public element must be {HASH_LEN} bytes")
        hasher.update(elem)
    return hasher.digest()


def tweak_h(pk_seed: bytes, adrs: ADRS, left: bytes, right: bytes) -> bytes:
    """FIPS-205 Merkle tree internal node hash H(PK.seed, ADRS, M_L || M_R)."""
    if adrs.type != ADRS_TREE:
        raise ValueError("tweak_h requires ADRS_TREE")
    if len(left) != HASH_LEN or len(right) != HASH_LEN:
        raise ValueError(f"Merkle children must be {HASH_LEN} bytes each")
    return hashlib.sha256(
        _pk_seed_block(pk_seed) + _TAG_MERKLE_H + adrs.to_bytes() + left + right
    ).digest()


def prf_msg(sk_prf: bytes, opt_rand: bytes, message: bytes) -> bytes:
    """FIPS-205 randomized message randomizer PRF_msg(SK.prf, opt_rand, M)."""
    if len(sk_prf) != HASH_LEN or len(opt_rand) != HASH_LEN:
        raise ValueError(f"sk_prf and opt_rand must be {HASH_LEN} bytes")
    return hmac.new(sk_prf, _TAG_PRF_MSG + opt_rand + message, hashlib.sha256).digest()


def h_msg(randomizer_r: bytes, pk_seed: bytes, pqc_merkle_root: bytes, message: bytes) -> bytes:
    """FIPS-205 domain-separated randomized message digest H_msg(R, PK.seed, PK.root, M)."""
    if len(randomizer_r) != HASH_LEN or len(pk_seed) != HASH_LEN or len(pqc_merkle_root) != HASH_LEN:
        raise ValueError(f"randomizer_r, pk_seed, and pqc_merkle_root must be {HASH_LEN} bytes")
    return hashlib.sha256(
        _TAG_H_MSG + randomizer_r + pk_seed + pqc_merkle_root + message
    ).digest()


# ---------------------------------------------------------------------------
# Base-16 Encoding & WOTS+ Operations
# ---------------------------------------------------------------------------

def base_w16(data: bytes, out_len: int) -> List[int]:
    """Converts big-endian bytes into `out_len` base-16 nibbles (FIPS-205 base_2^b)."""
    if out_len <= 0:
        raise ValueError("out_len must be positive")
    nibbles: List[int] = []
    for byte in data:
        nibbles.append((byte >> 4) & 0x0F)
        if len(nibbles) == out_len:
            return nibbles
        nibbles.append(byte & 0x0F)
        if len(nibbles) == out_len:
            return nibbles
    raise ValueError(f"Insufficient input bytes ({len(data)}) for {out_len} base-16 digits")


def compute_wots_checksum(msg_digits: Sequence[int]) -> Tuple[int, List[int]]:
    """Computes FIPS-205 WOTS+ checksum value and base-16 digits (len2=3)."""
    if len(msg_digits) != WOTS_LEN1:
        raise ValueError(f"Expected {WOTS_LEN1} message digits, got {len(msg_digits)}")
    csum = 0
    for digit in msg_digits:
        _require_int_range(digit, 0, WOTS_W - 1, "wots_digit")
        csum += (WOTS_W - 1) - digit
    # Shift by (8 - ((WOTS_LEN2 * WOTS_LOG_W) % 8)) % 8 = 4 bits into 2 big-endian bytes.
    csum_bytes = (csum << 4).to_bytes(2, "big")
    return csum, base_w16(csum_bytes, WOTS_LEN2)


def wots_chain(
    value: bytes,
    start_index: int,
    steps: int,
    pk_seed: bytes,
    adrs: ADRS,
) -> bytes:
    """Applies tweak_f iteratively `steps` times starting at `start_index`."""
    if len(value) != HASH_LEN:
        raise ValueError(f"Chain element must be {HASH_LEN} bytes")
    _require_int_range(start_index, 0, WOTS_W - 1, "start_index")
    _require_int_range(steps, 0, WOTS_W - 1 - start_index, "steps")
    current = value
    chain_adrs = adrs.copy(type=ADRS_WOTS_HASH)
    for step in range(start_index, start_index + steps):
        chain_adrs.hash_address = step
        current = tweak_f(pk_seed, chain_adrs, current)
    return current


def wots_pk_gen(sk_seed: bytes, pk_seed: bytes, adrs: ADRS) -> bytes:
    """Computes the compressed 32-byte WOTS+ public key for one leaf ADRS."""
    pk_elements: List[bytes] = []
    for chain_idx in range(WOTS_LEN):
        prf_adrs = adrs.copy(type=ADRS_WOTS_PRF, chain_address=chain_idx, hash_address=0)
        sk_i = tweak_prf_wots(pk_seed, sk_seed, prf_adrs)
        chain_adrs = adrs.copy(type=ADRS_WOTS_HASH, chain_address=chain_idx, hash_address=0)
        pk_elements.append(wots_chain(sk_i, 0, WOTS_W - 1, pk_seed, chain_adrs))
    pk_adrs = adrs.copy(type=ADRS_WOTS_PK, chain_address=0, hash_address=0)
    return tweak_t_l(pk_seed, pk_adrs, pk_elements)


def wots_sign_digest(
    digest: bytes,
    sk_seed: bytes,
    pk_seed: bytes,
    adrs: ADRS,
) -> Dict[str, Any]:
    """Signs a 32-byte digest with WOTS+ (64 message chains + 3 checksum chains)."""
    if len(digest) != HASH_LEN:
        raise ValueError(f"digest must be {HASH_LEN} bytes")
    msg_digits = base_w16(digest, WOTS_LEN1)
    csum, csum_digits = compute_wots_checksum(msg_digits)
    all_digits = msg_digits + csum_digits

    chains_hex: List[str] = []
    for chain_idx, steps in enumerate(all_digits):
        prf_adrs = adrs.copy(type=ADRS_WOTS_PRF, chain_address=chain_idx, hash_address=0)
        sk_i = tweak_prf_wots(pk_seed, sk_seed, prf_adrs)
        chain_adrs = adrs.copy(type=ADRS_WOTS_HASH, chain_address=chain_idx, hash_address=0)
        sig_i = wots_chain(sk_i, 0, steps, pk_seed, chain_adrs)
        chains_hex.append(sig_i.hex())

    return {
        "wots_chains": chains_hex[:WOTS_LEN1],
        "checksum_chains": chains_hex[WOTS_LEN1:],
        "checksum": csum,
        "checksum_digits": csum_digits,
    }


def wots_pk_from_sig(
    digest: bytes,
    wots_chains_hex: Sequence[str],
    checksum_chains_hex: Sequence[str],
    pk_seed: bytes,
    adrs: ADRS,
    claimed_checksum: Optional[int] = None,
    claimed_checksum_digits: Optional[Sequence[int]] = None,
) -> Tuple[bytes, int, List[int]]:
    """
    Reconstructs the candidate 32-byte WOTS+ public key from signature chains and digest.
    Raises ValueError on any malformed chain or checksum mismatch.
    """
    if len(digest) != HASH_LEN:
        raise ValueError(f"digest must be {HASH_LEN} bytes")
    if not isinstance(wots_chains_hex, (list, tuple)) or len(wots_chains_hex) != WOTS_LEN1:
        raise ValueError(f"wots_chains must contain exactly {WOTS_LEN1} chains")
    if not isinstance(checksum_chains_hex, (list, tuple)) or len(checksum_chains_hex) != WOTS_LEN2:
        raise ValueError(f"checksum_chains must contain exactly {WOTS_LEN2} chains")

    msg_digits = base_w16(digest, WOTS_LEN1)
    expected_csum, expected_csum_digits = compute_wots_checksum(msg_digits)

    if claimed_checksum is not None:
        if not _is_strict_int(claimed_checksum) or claimed_checksum != expected_csum:
            raise ValueError(
                f"WOTS+ checksum mismatch: claimed={claimed_checksum}, expected={expected_csum}"
            )
    if claimed_checksum_digits is not None:
        if (
            not isinstance(claimed_checksum_digits, (list, tuple))
            or len(claimed_checksum_digits) != WOTS_LEN2
            or any(not _is_strict_int(d) for d in claimed_checksum_digits)
            or list(claimed_checksum_digits) != expected_csum_digits
        ):
            raise ValueError("WOTS+ checksum_digits mismatch")

    all_digits = msg_digits + expected_csum_digits
    all_chains = list(wots_chains_hex) + list(checksum_chains_hex)
    pk_elements: List[bytes] = []
    for chain_idx, (sig_hex, step_start) in enumerate(zip(all_chains, all_digits)):
        sig_bytes = _decode_exact_hex(sig_hex, HASH_LEN, f"chain[{chain_idx}]")
        chain_adrs = adrs.copy(type=ADRS_WOTS_HASH, chain_address=chain_idx, hash_address=0)
        pk_i = wots_chain(
            sig_bytes,
            step_start,
            (WOTS_W - 1) - step_start,
            pk_seed,
            chain_adrs,
        )
        pk_elements.append(pk_i)

    pk_adrs = adrs.copy(type=ADRS_WOTS_PK, chain_address=0, hash_address=0)
    return tweak_t_l(pk_seed, pk_adrs, pk_elements), expected_csum, expected_csum_digits


# ---------------------------------------------------------------------------
# XMSS-Style Merkle Tree Construction & Auth Path Verification
# ---------------------------------------------------------------------------

def build_wots_merkle_tree(
    sk_seed: bytes,
    pk_seed: bytes,
    tree_height: int,
    layer_address: int = 0,
    tree_address: int = 0,
) -> List[List[bytes]]:
    """Constructs all levels of a 2^tree_height WOTS+ Merkle signature tree."""
    _require_int_range(tree_height, 1, MAX_TREE_HEIGHT, "tree_height")
    num_leaves = 1 << tree_height
    leaves: List[bytes] = []
    for idx in range(num_leaves):
        leaf_adrs = ADRS(
            layer_address=layer_address,
            tree_address=tree_address,
            key_pair_address=idx,
        )
        leaves.append(wots_pk_gen(sk_seed, pk_seed, leaf_adrs))

    levels: List[List[bytes]] = [leaves]
    current = leaves
    for height in range(1, tree_height + 1):
        next_level: List[bytes] = []
        tree_adrs = ADRS(
            layer_address=layer_address,
            tree_address=tree_address,
            type=ADRS_TREE,
            tree_height=height,
        )
        for node_idx in range(len(current) // 2):
            tree_adrs.tree_index = node_idx
            parent = tweak_h(
                pk_seed,
                tree_adrs,
                current[2 * node_idx],
                current[2 * node_idx + 1],
            )
            next_level.append(parent)
        levels.append(next_level)
        current = next_level
    return levels


def extract_merkle_auth_path(levels: Sequence[Sequence[bytes]], leaf_index: int) -> List[Dict[str, Any]]:
    """Extracts the bottom-up Merkle authentication path for `leaf_index`."""
    tree_height = len(levels) - 1
    _require_int_range(leaf_index, 0, (1 << tree_height) - 1, "leaf_index")
    auth_path: List[Dict[str, Any]] = []
    idx = leaf_index
    for level in range(tree_height):
        sibling_idx = idx ^ 1
        is_right_sibling = (idx & 1) == 0
        auth_path.append(
            {
                "level": level,
                "direction": "RIGHT" if is_right_sibling else "LEFT",
                "sibling_hash": levels[level][sibling_idx].hex(),
            }
        )
        idx >>= 1
    return auth_path


def compute_merkle_root_from_leaf(
    leaf_pk: bytes,
    leaf_index: int,
    auth_path: Sequence[Dict[str, Any]],
    pk_seed: bytes,
    tree_height: int,
    layer_address: int = 0,
    tree_address: int = 0,
) -> bytes:
    """Climbs the domain-separated Merkle authentication path from `leaf_pk` to the root."""
    if len(leaf_pk) != HASH_LEN:
        raise ValueError(f"leaf_pk must be {HASH_LEN} bytes")
    _require_int_range(tree_height, 1, MAX_TREE_HEIGHT, "tree_height")
    _require_int_range(leaf_index, 0, (1 << tree_height) - 1, "leaf_index")
    if not isinstance(auth_path, (list, tuple)) or len(auth_path) != tree_height:
        raise ValueError(f"auth_path must have length {tree_height}")

    node = leaf_pk
    idx = leaf_index
    for lvl in range(tree_height):
        step = auth_path[lvl]
        if not isinstance(step, dict):
            raise ValueError(f"auth_path[{lvl}] must be a dict")
        if "level" in step:
            if not _is_strict_int(step["level"]) or step["level"] != lvl:
                raise ValueError(f"auth_path[{lvl}] level mismatch: {step['level']}")
        expected_dir = "RIGHT" if (idx & 1) == 0 else "LEFT"
        if "direction" in step and step["direction"] != expected_dir:
            raise ValueError(
                f"auth_path[{lvl}] direction mismatch: got {step['direction']}, expected {expected_dir}"
            )
        sibling = _decode_exact_hex(step.get("sibling_hash"), HASH_LEN, f"auth_path[{lvl}].sibling_hash")
        tree_adrs = ADRS(
            layer_address=layer_address,
            tree_address=tree_address,
            type=ADRS_TREE,
            tree_height=lvl + 1,
            tree_index=idx >> 1,
        )
        if (idx & 1) == 0:
            node = tweak_h(pk_seed, tree_adrs, node, sibling)
        else:
            node = tweak_h(pk_seed, tree_adrs, sibling, node)
        idx >>= 1
    return node


# ---------------------------------------------------------------------------
# Hybrid Ed25519 + PQC Merkle Signer, Keyring & Verifier
# ---------------------------------------------------------------------------

def _hybrid_ed25519_payload(
    message_bytes: bytes,
    audit_merkle_root: str,
    pk_seed: bytes,
    pqc_merkle_root: bytes,
    leaf_index: int,
    randomizer_r: bytes,
) -> bytes:
    msg_digest = hashlib.sha256(message_bytes).digest()
    return (
        _TAG_HYBRID_ED25519
        + msg_digest
        + audit_merkle_root.encode("utf-8")
        + b"\x00"
        + pk_seed
        + pqc_merkle_root
        + leaf_index.to_bytes(4, "big")
        + randomizer_r
    )


class HybridPQCMerkleSigner:
    """
    Stateful FIPS-205-style WOTS+ Merkle Signer paired with an Ed25519 hybrid co-signer.
    Each signature consumes a distinct WOTS+ one-time leaf index (0 .. 2^tree_height - 1).
    """

    def __init__(
        self,
        tree_height: int = DEFAULT_TREE_HEIGHT,
        layer_address: int = 0,
        tree_address: int = 0,
        master_seed: Optional[bytes] = None,
    ):
        _require_int_range(tree_height, 1, MAX_TREE_HEIGHT, "tree_height")
        _require_int_range(layer_address, 0, (1 << 32) - 1, "layer_address")
        _require_int_range(tree_address, 0, (1 << 96) - 1, "tree_address")

        self.tree_height = tree_height
        self.layer_address = layer_address
        self.tree_address = tree_address
        self.max_signatures = 1 << tree_height

        if master_seed is not None:
            if len(master_seed) < 32:
                raise ValueError("master_seed must be at least 32 bytes")
            self._sk_seed = hashlib.sha256(b"PQC-SK-SEED\x00" + master_seed).digest()
            self._sk_prf = hashlib.sha256(b"PQC-SK-PRF\x00" + master_seed).digest()
            self._pk_seed = hashlib.sha256(b"PQC-PK-SEED\x00" + master_seed).digest()
            ed_seed = hashlib.sha256(b"HYBRID-ED25519-SK\x00" + master_seed).digest()
            self._ed25519_private_key = Ed25519PrivateKey.from_private_bytes(ed_seed)
        else:
            self._sk_seed = secrets.token_bytes(HASH_LEN)
            self._sk_prf = secrets.token_bytes(HASH_LEN)
            self._pk_seed = secrets.token_bytes(HASH_LEN)
            self._ed25519_private_key = Ed25519PrivateKey.generate()

        self._ed25519_public_key = self._ed25519_private_key.public_key()
        self._levels = build_wots_merkle_tree(
            self._sk_seed,
            self._pk_seed,
            tree_height=self.tree_height,
            layer_address=self.layer_address,
            tree_address=self.tree_address,
        )
        self._pqc_merkle_root = self._levels[-1][0]
        self._next_leaf_index = 0
        self._used_leaves: set[int] = set()
        self._lock = threading.Lock()

    @property
    def pqc_merkle_root_hex(self) -> str:
        return self._pqc_merkle_root.hex()

    @property
    def pk_seed_hex(self) -> str:
        return self._pk_seed.hex()

    @property
    def ed25519_public_key_b64(self) -> str:
        raw = self._ed25519_public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
        return base64.b64encode(raw).decode("ascii")

    @property
    def key_id(self) -> str:
        return f"pqc_mk_{self.pqc_merkle_root_hex[:16]}"

    @property
    def remaining_signatures(self) -> int:
        with self._lock:
            return self.max_signatures - len(self._used_leaves)

    def public_key_dict(self) -> Dict[str, Any]:
        """Exports the public verification key bundle."""
        return {
            "key_id": self.key_id,
            "scheme": PQC_MERKLE_SCHEME,
            "tree_height": self.tree_height,
            "layer_address": self.layer_address,
            "tree_address": self.tree_address,
            "pk_seed": self.pk_seed_hex,
            "pqc_merkle_root": self.pqc_merkle_root_hex,
            "ed25519_public_key_b64": self.ed25519_public_key_b64,
        }

    def _claim_leaf_index(self, explicit_leaf_index: Optional[int]) -> int:
        with self._lock:
            if explicit_leaf_index is not None:
                _require_int_range(explicit_leaf_index, 0, self.max_signatures - 1, "leaf_index")
                if explicit_leaf_index in self._used_leaves:
                    raise WOTSKeyExhaustedError(
                        f"WOTS+ leaf_index {explicit_leaf_index} has already been used"
                    )
                self._used_leaves.add(explicit_leaf_index)
                while self._next_leaf_index in self._used_leaves:
                    self._next_leaf_index += 1
                return explicit_leaf_index

            while self._next_leaf_index in self._used_leaves:
                self._next_leaf_index += 1
            if self._next_leaf_index >= self.max_signatures:
                raise WOTSKeyExhaustedError(
                    f"WOTS+ Merkle tree epoch {self.key_id} exhausted ({self.max_signatures} leaves used)"
                )
            idx = self._next_leaf_index
            self._used_leaves.add(idx)
            self._next_leaf_index += 1
            return idx

    def sign_merkle_snapshot(
        self,
        snapshot: Dict[str, Any],
        leaf_index: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Signs an audit Merkle root snapshot dictionary with WOTS+ + Merkle auth path + Ed25519."""
        if not isinstance(snapshot, dict) or not snapshot:
            raise ValueError("snapshot must be a non-empty dictionary")
        snapshot_copy = dict(snapshot)
        audit_root = str(snapshot_copy.get("merkle_root", ""))
        if not audit_root:
            raise ValueError("snapshot must include a non-empty 'merkle_root'")
        message_bytes = canonical_json_bytes(snapshot_copy)
        return self._sign_canonical(
            message_bytes=message_bytes,
            audit_merkle_root=audit_root,
            snapshot_payload=snapshot_copy,
            message_payload=None,
            message_encoding="canonical-json-snapshot",
            explicit_leaf_index=leaf_index,
        )

    def sign_message(
        self,
        message: Union[bytes, str, Dict[str, Any]],
        merkle_root: Optional[str] = None,
        leaf_index: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Signs an arbitrary message (bytes, str, or dict) with hybrid WOTS+ Merkle + Ed25519."""
        if isinstance(message, dict):
            msg_copy = dict(message)
            message_bytes = canonical_json_bytes(msg_copy)
            audit_root = merkle_root if merkle_root is not None else str(msg_copy.get("merkle_root", ""))
            return self._sign_canonical(
                message_bytes=message_bytes,
                audit_merkle_root=audit_root,
                snapshot_payload=None,
                message_payload=msg_copy,
                message_encoding="json",
                explicit_leaf_index=leaf_index,
            )
        if isinstance(message, str):
            message_bytes = message.encode("utf-8")
            audit_root = merkle_root or ""
            return self._sign_canonical(
                message_bytes=message_bytes,
                audit_merkle_root=audit_root,
                snapshot_payload=None,
                message_payload=message,
                message_encoding="utf-8",
                explicit_leaf_index=leaf_index,
            )
        if isinstance(message, (bytes, bytearray)):
            message_bytes = bytes(message)
            audit_root = merkle_root or ""
            return self._sign_canonical(
                message_bytes=message_bytes,
                audit_merkle_root=audit_root,
                snapshot_payload=None,
                message_payload=base64.b64encode(message_bytes).decode("ascii"),
                message_encoding="base64",
                explicit_leaf_index=leaf_index,
            )
        raise TypeError("message must be dict, str, or bytes")

    def _sign_canonical(
        self,
        message_bytes: bytes,
        audit_merkle_root: str,
        snapshot_payload: Optional[Dict[str, Any]],
        message_payload: Optional[Union[str, Dict[str, Any]]],
        message_encoding: str,
        explicit_leaf_index: Optional[int],
    ) -> Dict[str, Any]:
        leaf_idx = self._claim_leaf_index(explicit_leaf_index)
        opt_rand = secrets.token_bytes(HASH_LEN)
        randomizer_r = prf_msg(self._sk_prf, opt_rand, message_bytes)
        digest = h_msg(randomizer_r, self._pk_seed, self._pqc_merkle_root, message_bytes)

        leaf_adrs = ADRS(
            layer_address=self.layer_address,
            tree_address=self.tree_address,
            key_pair_address=leaf_idx,
        )
        wots_sig = wots_sign_digest(digest, self._sk_seed, self._pk_seed, leaf_adrs)
        auth_path = extract_merkle_auth_path(self._levels, leaf_idx)

        hybrid_payload = _hybrid_ed25519_payload(
            message_bytes=message_bytes,
            audit_merkle_root=audit_merkle_root,
            pk_seed=self._pk_seed,
            pqc_merkle_root=self._pqc_merkle_root,
            leaf_index=leaf_idx,
            randomizer_r=randomizer_r,
        )
        ed_sig = self._ed25519_private_key.sign(hybrid_payload)

        bundle: Dict[str, Any] = {
            "scheme": PQC_MERKLE_SCHEME,
            "key_id": self.key_id,
            "signed_at": round(time.time(), 6),
            "merkle_root": audit_merkle_root,
            "message_sha256": hashlib.sha256(message_bytes).hexdigest(),
            "message_encoding": message_encoding,
            "pqc_signature": {
                "algorithm": PQC_ALGORITHM_NAME,
                "w": WOTS_W,
                "hash_bytes": HASH_LEN,
                "len1": WOTS_LEN1,
                "len2": WOTS_LEN2,
                "tree_height": self.tree_height,
                "layer_address": self.layer_address,
                "tree_address": self.tree_address,
                "leaf_index": leaf_idx,
                "randomizer_r": randomizer_r.hex(),
                "digest_hex": digest.hex(),
                "checksum": wots_sig["checksum"],
                "checksum_digits": wots_sig["checksum_digits"],
                "wots_chains": wots_sig["wots_chains"],
                "checksum_chains": wots_sig["checksum_chains"],
                "auth_path": auth_path,
                "pqc_merkle_root": self.pqc_merkle_root_hex,
            },
            "ed25519_signature": {
                "algorithm": "Ed25519",
                "signature_b64": base64.b64encode(ed_sig).decode("ascii"),
                "public_key_b64": self.ed25519_public_key_b64,
                "signed_domain": _HYBRID_ED25519_DOMAIN_NAME,
            },
            "public_key": self.public_key_dict(),
        }
        if snapshot_payload is not None:
            bundle["snapshot"] = snapshot_payload
        if message_payload is not None:
            bundle["message"] = message_payload
        return bundle


class PQCMerkleKeyring:
    """
    Thread-safe epoch keyring that rotates to a fresh HybridPQCMerkleSigner tree
    automatically once all 2^h one-time WOTS+ leaves of an epoch are consumed.
    """

    def __init__(self, tree_height: int = DEFAULT_TREE_HEIGHT, max_retained_keys: int = 1000):
        _require_int_range(tree_height, 1, MAX_TREE_HEIGHT, "tree_height")
        self.tree_height = tree_height
        self.max_retained_keys = max(1, max_retained_keys)
        self._lock = threading.Lock()
        self._epoch = 0
        self._signer: Optional[HybridPQCMerkleSigner] = None
        self._public_keys: Dict[str, Dict[str, Any]] = {}

    def _ensure_active_signer_locked(self) -> HybridPQCMerkleSigner:
        if self._signer is None or self._signer.remaining_signatures <= 0:
            self._signer = HybridPQCMerkleSigner(
                tree_height=self.tree_height,
                layer_address=0,
                tree_address=self._epoch,
            )
            self._epoch += 1
            pk = self._signer.public_key_dict()
            self._public_keys[pk["key_id"]] = pk
            if len(self._public_keys) > self.max_retained_keys:
                oldest = next(iter(self._public_keys))
                if oldest != pk["key_id"]:
                    self._public_keys.pop(oldest, None)
        return self._signer

    def get_active_public_key(self) -> Dict[str, Any]:
        with self._lock:
            signer = self._ensure_active_signer_locked()
            return dict(signer.public_key_dict())

    def get_trusted_public_key(self, key_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            pk = self._public_keys.get(key_id)
            return dict(pk) if pk is not None else None

    def sign_snapshot(self, snapshot: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            signer = self._ensure_active_signer_locked()
            return signer.sign_merkle_snapshot(snapshot)


# ---------------------------------------------------------------------------
# Offline Cryptographic Verification
# ---------------------------------------------------------------------------

def _extract_bundle_message(bundle: Dict[str, Any]) -> Tuple[bytes, str]:
    """Reconstructs exact signed message bytes and audit_merkle_root from bundle."""
    encoding = bundle.get("message_encoding")
    has_snapshot = "snapshot" in bundle and bundle["snapshot"] is not None
    has_message = "message" in bundle and bundle["message"] is not None

    if has_snapshot and has_message:
        raise ValueError("Bundle must not include both 'snapshot' and 'message'")
    if not has_snapshot and not has_message:
        raise ValueError("Bundle missing signed 'snapshot' or 'message'")

    if has_snapshot:
        snapshot = bundle["snapshot"]
        if not isinstance(snapshot, dict) or not snapshot:
            raise ValueError("'snapshot' must be a non-empty dict")
        if encoding not in (None, "canonical-json-snapshot"):
            raise ValueError(f"Unexpected message_encoding for snapshot: {encoding}")
        audit_root = str(snapshot.get("merkle_root", ""))
        if not audit_root:
            raise ValueError("'snapshot.merkle_root' must be non-empty")
        if "merkle_root" in bundle and bundle["merkle_root"] is not None:
            if not isinstance(bundle["merkle_root"], str) or not hmac.compare_digest(
                bundle["merkle_root"], audit_root
            ):
                raise ValueError("Top-level 'merkle_root' disagrees with 'snapshot.merkle_root'")
        return canonical_json_bytes(snapshot), audit_root

    msg = bundle["message"]
    audit_root = str(bundle.get("merkle_root") or "")
    if isinstance(msg, dict):
        if encoding not in (None, "json"):
            raise ValueError(f"Unexpected message_encoding for dict message: {encoding}")
        if "merkle_root" in msg and bundle.get("merkle_root") is not None:
            if not hmac.compare_digest(str(msg["merkle_root"]), audit_root):
                raise ValueError("Top-level 'merkle_root' disagrees with 'message.merkle_root'")
        return canonical_json_bytes(msg), audit_root

    if isinstance(msg, str):
        if encoding == "base64":
            raw = base64.b64decode(msg.encode("ascii"), validate=True)
            if base64.b64encode(raw).decode("ascii") != msg:
                raise ValueError("Non-canonical base64 payload in 'message'")
            return raw, audit_root
        if encoding in (None, "utf-8"):
            return msg.encode("utf-8"), audit_root
        raise ValueError(f"Unsupported message_encoding: {encoding}")

    raise ValueError("Unsupported 'message' type in bundle")


def _check_trusted_public_key(
    bundle_pk: Dict[str, Any],
    trusted_pk: Dict[str, Any],
) -> Optional[str]:
    if not isinstance(trusted_pk, dict):
        return "trusted_public_key must be a dict"
    required_str = ("pk_seed", "pqc_merkle_root", "ed25519_public_key_b64")
    for field in required_str:
        b_val = bundle_pk.get(field)
        t_val = trusted_pk.get(field)
        if not isinstance(b_val, str) or not isinstance(t_val, str) or not hmac.compare_digest(b_val, t_val):
            return f"Public key mismatch against trusted key on '{field}'"
    if "key_id" in trusted_pk:
        b_kid = bundle_pk.get("key_id")
        t_kid = trusted_pk.get("key_id")
        if not isinstance(b_kid, str) or not isinstance(t_kid, str) or not hmac.compare_digest(b_kid, t_kid):
            return "Public key key_id mismatch against trusted key"
    for int_field in ("tree_height", "layer_address", "tree_address"):
        if int_field in trusted_pk and bundle_pk.get(int_field) != trusted_pk.get(int_field):
            return f"Public key '{int_field}' mismatch against trusted key"
    return None


def verify_hybrid_pqc_merkle_signature(
    bundle: Dict[str, Any],
    trusted_public_key: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Standalone cryptographic verifier for Phase 2 Hybrid PQC Merkle Audit Signatures.
    Rejects any 1-bit tamper in message/snapshot, Merkle root, WOTS+ chains, checksum,
    Merkle authentication path, public key, or Ed25519 co-signature.
    """
    reasons: List[str] = []
    wots_valid = False
    checksum_valid = False
    merkle_auth_valid = False
    ed25519_valid = False
    trusted_key_matched: Optional[bool] = None
    leaf_index: Optional[int] = None
    key_id: Optional[str] = None
    audit_merkle_root: str = ""
    pqc_merkle_root_hex: str = ""

    def _result() -> Dict[str, Any]:
        overall = (
            len(reasons) == 0
            and checksum_valid
            and wots_valid
            and merkle_auth_valid
            and ed25519_valid
            and (trusted_key_matched is not False)
        )
        return {
            "valid": overall,
            "is_valid": overall,
            "wots_valid": wots_valid,
            "checksum_valid": checksum_valid,
            "merkle_auth_valid": merkle_auth_valid,
            "ed25519_valid": ed25519_valid,
            "trusted_key_matched": trusted_key_matched,
            "tampering_detected": not overall,
            "failure_reason": reasons[0] if reasons else None,
            "failure_reasons": reasons,
            "scheme": PQC_MERKLE_SCHEME,
            "key_id": key_id,
            "leaf_index": leaf_index,
            "audit_merkle_root": audit_merkle_root,
            "pqc_merkle_root": pqc_merkle_root_hex,
        }

    if not isinstance(bundle, dict):
        reasons.append("Signed bundle must be a dictionary")
        return _result()

    if bundle.get("scheme") != PQC_MERKLE_SCHEME:
        reasons.append(f"Unsupported or tampered scheme: {bundle.get('scheme')}")

    public_key = bundle.get("public_key")
    pqc_sig = bundle.get("pqc_signature")
    ed_sig_obj = bundle.get("ed25519_signature")
    if not isinstance(public_key, dict) or not isinstance(pqc_sig, dict) or not isinstance(ed_sig_obj, dict):
        reasons.append("Missing required 'public_key', 'pqc_signature', or 'ed25519_signature' section")
        return _result()

    # 1. Validate public key material
    try:
        tree_height = _require_int_range(public_key.get("tree_height"), 1, MAX_TREE_HEIGHT, "public_key.tree_height")
        layer_address = _require_int_range(public_key.get("layer_address"), 0, (1 << 32) - 1, "public_key.layer_address")
        tree_address = _require_int_range(public_key.get("tree_address"), 0, (1 << 96) - 1, "public_key.tree_address")
        pk_seed = _decode_exact_hex(public_key.get("pk_seed"), HASH_LEN, "public_key.pk_seed")
        pqc_merkle_root = _decode_exact_hex(public_key.get("pqc_merkle_root"), HASH_LEN, "public_key.pqc_merkle_root")
        pqc_merkle_root_hex = pqc_merkle_root.hex()
        ed_pk_raw = _decode_strict_b64(public_key.get("ed25519_public_key_b64"), 32, "public_key.ed25519_public_key_b64")
        ed_pub = Ed25519PublicKey.from_public_bytes(ed_pk_raw)

        expected_key_id = f"pqc_mk_{pqc_merkle_root_hex[:16]}"
        key_id = public_key.get("key_id")
        if not isinstance(key_id, str) or not hmac.compare_digest(key_id, expected_key_id):
            reasons.append("public_key.key_id does not match pqc_merkle_root fingerprint")
        if "key_id" in bundle and (
            not isinstance(bundle.get("key_id"), str)
            or not hmac.compare_digest(bundle["key_id"], expected_key_id)
        ):
            reasons.append("Top-level key_id does not match public_key.key_id")
        if "scheme" in public_key and public_key["scheme"] != PQC_MERKLE_SCHEME:
            reasons.append("public_key.scheme mismatch")
    except Exception as exc:
        reasons.append(f"Invalid public_key metadata: {exc}")
        return _result()

    if trusted_public_key is not None:
        trust_err = _check_trusted_public_key(public_key, trusted_public_key)
        if trust_err is not None:
            trusted_key_matched = False
            reasons.append(trust_err)
        else:
            trusted_key_matched = True

    # 2. Extract and hash signed message / snapshot
    try:
        message_bytes, audit_merkle_root = _extract_bundle_message(bundle)
        recomputed_msg_sha256 = hashlib.sha256(message_bytes).hexdigest()
        if "message_sha256" in bundle:
            claimed_msg_sha256 = bundle.get("message_sha256")
            if not isinstance(claimed_msg_sha256, str) or not hmac.compare_digest(
                claimed_msg_sha256, recomputed_msg_sha256
            ):
                reasons.append("message_sha256 mismatch against canonical message/snapshot bytes")
    except Exception as exc:
        reasons.append(f"Message/snapshot integrity error: {exc}")
        return _result()

    # 3. Parse PQC signature header fields needed for hybrid binding
    try:
        if pqc_sig.get("algorithm") != PQC_ALGORITHM_NAME:
            reasons.append(f"Invalid PQC algorithm: {pqc_sig.get('algorithm')}")
        if pqc_sig.get("w") != WOTS_W or isinstance(pqc_sig.get("w"), bool):
            reasons.append("Invalid WOTS+ Winternitz parameter w")
        if pqc_sig.get("hash_bytes") != HASH_LEN or isinstance(pqc_sig.get("hash_bytes"), bool):
            reasons.append("Invalid WOTS+ hash_bytes parameter")
        if pqc_sig.get("len1") != WOTS_LEN1 or pqc_sig.get("len2") != WOTS_LEN2:
            reasons.append("Invalid WOTS+ chain length parameters")
        if pqc_sig.get("tree_height") != tree_height or isinstance(pqc_sig.get("tree_height"), bool):
            reasons.append("pqc_signature.tree_height mismatches public_key")
        if pqc_sig.get("layer_address") != layer_address or isinstance(pqc_sig.get("layer_address"), bool):
            reasons.append("pqc_signature.layer_address mismatches public_key")
        if pqc_sig.get("tree_address") != tree_address or isinstance(pqc_sig.get("tree_address"), bool):
            reasons.append("pqc_signature.tree_address mismatches public_key")

        claimed_pqc_root = pqc_sig.get("pqc_merkle_root")
        if not isinstance(claimed_pqc_root, str) or not hmac.compare_digest(
            claimed_pqc_root.lower(), pqc_merkle_root_hex
        ) or claimed_pqc_root != pqc_merkle_root_hex:
            reasons.append("pqc_signature.pqc_merkle_root mismatches public_key.pqc_merkle_root")

        leaf_index = _require_int_range(
            pqc_sig.get("leaf_index"), 0, (1 << tree_height) - 1, "pqc_signature.leaf_index"
        )
        randomizer_r = _decode_exact_hex(pqc_sig.get("randomizer_r"), HASH_LEN, "pqc_signature.randomizer_r")
    except Exception as exc:
        reasons.append(f"Malformed pqc_signature header: {exc}")
        return _result()

    # 4. Verify Ed25519 hybrid co-signature independently so ed25519_valid is accurate
    try:
        if ed_sig_obj.get("algorithm") != "Ed25519":
            raise ValueError("Invalid Ed25519 algorithm identifier")
        if ed_sig_obj.get("signed_domain") != _HYBRID_ED25519_DOMAIN_NAME:
            raise ValueError("Invalid Ed25519 signed_domain")
        ed_sig_pk_b64 = ed_sig_obj.get("public_key_b64")
        if not isinstance(ed_sig_pk_b64, str) or not hmac.compare_digest(
            ed_sig_pk_b64, public_key["ed25519_public_key_b64"]
        ):
            raise ValueError("ed25519_signature.public_key_b64 mismatches public_key")
        ed_sig_bytes = _decode_strict_b64(ed_sig_obj.get("signature_b64"), 64, "ed25519_signature.signature_b64")
        hybrid_payload = _hybrid_ed25519_payload(
            message_bytes=message_bytes,
            audit_merkle_root=audit_merkle_root,
            pk_seed=pk_seed,
            pqc_merkle_root=pqc_merkle_root,
            leaf_index=leaf_index,
            randomizer_r=randomizer_r,
        )
        ed_pub.verify(ed_sig_bytes, hybrid_payload)
        ed25519_valid = True
    except (InvalidSignature, ValueError) as exc:
        ed25519_valid = False
        reasons.append(f"Ed25519 co-signature verification failed: {exc}")

    # 5. Verify WOTS+ digest, checksum, chains, and Merkle authentication path
    try:
        recomputed_digest = h_msg(randomizer_r, pk_seed, pqc_merkle_root, message_bytes)
        claimed_digest = pqc_sig.get("digest_hex")
        if not isinstance(claimed_digest, str) or not hmac.compare_digest(
            claimed_digest, recomputed_digest.hex()
        ):
            reasons.append("pqc_signature.digest_hex mismatch against H_msg")

        leaf_adrs = ADRS(
            layer_address=layer_address,
            tree_address=tree_address,
            key_pair_address=leaf_index,
        )
        candidate_leaf_pk, _, _ = wots_pk_from_sig(
            digest=recomputed_digest,
            wots_chains_hex=pqc_sig.get("wots_chains"),
            checksum_chains_hex=pqc_sig.get("checksum_chains"),
            pk_seed=pk_seed,
            adrs=leaf_adrs,
            claimed_checksum=pqc_sig.get("checksum"),
            claimed_checksum_digits=pqc_sig.get("checksum_digits"),
        )
        checksum_valid = True

        reconstructed_root = compute_merkle_root_from_leaf(
            leaf_pk=candidate_leaf_pk,
            leaf_index=leaf_index,
            auth_path=pqc_sig.get("auth_path"),
            pk_seed=pk_seed,
            tree_height=tree_height,
            layer_address=layer_address,
            tree_address=tree_address,
        )
        if hmac.compare_digest(reconstructed_root, pqc_merkle_root):
            merkle_auth_valid = True
            wots_valid = True
        else:
            merkle_auth_valid = False
            wots_valid = False
            reasons.append("WOTS+ Merkle authentication path root mismatch")
    except ValueError as exc:
        msg = str(exc)
        if "checksum" in msg.lower():
            checksum_valid = False
        wots_valid = False
        merkle_auth_valid = False
        reasons.append(f"PQC WOTS+/Merkle verification failed: {msg}")
    except Exception as exc:
        wots_valid = False
        merkle_auth_valid = False
        reasons.append(f"PQC WOTS+/Merkle verification error: {exc}")

    return _result()
