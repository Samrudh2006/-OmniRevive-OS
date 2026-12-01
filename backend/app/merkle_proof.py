"""
OmniRevive-OS Standalone Merkle Tree Proof & RFC 6962 Verifier
=============================================================
Research Foundations:
- "Certificate Transparency" (RFC 6962 - Merkle Tree Hash & Audit Paths)
- "Efficient Data Structures for Tamper-Evident Logging" (Crosby & Wallach, USENIX Security)

Generates and cryptographically verifies Merkle Audit Inclusion Proofs:
- Leaf Hash: SHA-256(0x00 || Leaf Data)
- Internal Node Hash: SHA-256(0x01 || Left Child Hash || Right Child Hash)
- Standalone verification function requiring ZERO database access.
"""

import hashlib
import json
import logging
import time
from typing import Dict, List, Any, Optional, Tuple

from backend.app.pqc_merkle import (
    HybridPQCMerkleSigner,
    PQCMerkleKeyring,
    verify_hybrid_pqc_merkle_signature,
)

logger = logging.getLogger("OmniRevive.MerkleProof")
_default_merkle_keyring = PQCMerkleKeyring()

def sha256_bytes(data: bytes) -> str:
    """Computes standard SHA-256 hexadecimal digest."""
    return hashlib.sha256(data).hexdigest()

def hash_leaf(leaf_data: str) -> str:
    """RFC 6962 Leaf Hash with 0x00 domain separator to prevent second-preimage attacks."""
    return sha256_bytes(b"\x00" + leaf_data.encode("utf-8"))

def hash_children(left_hex: str, right_hex: str) -> str:
    """RFC 6962 Internal Node Hash with 0x01 domain separator."""
    left_bytes = bytes.fromhex(left_hex)
    right_bytes = bytes.fromhex(right_hex)
    return sha256_bytes(b"\x01" + left_bytes + right_bytes)

class CompactMerkleTree:
    """
    Constructs an in-memory Merkle Tree from a list of transaction leaves and generates audit paths.
    """
    def __init__(self, leaves: List[str]):
        self.raw_leaves = leaves
        self.leaf_hashes = [hash_leaf(l) for l in leaves] if leaves else [hash_leaf("GENESIS_LEAF")]
        self.levels: List[List[str]] = [self.leaf_hashes]
        self._build_tree()

    def _build_tree(self):
        current = self.leaf_hashes
        while len(current) > 1:
            next_level = []
            for i in range(0, len(current), 2):
                left = current[i]
                right = current[i + 1] if (i + 1) < len(current) else current[i]
                parent = hash_children(left, right)
                next_level.append(parent)
            self.levels.append(next_level)
            current = next_level

    @property
    def root_hash(self) -> str:
        """Returns the top-level Merkle Root hash."""
        return self.levels[-1][0]

    def get_audit_proof(self, leaf_index: int) -> Dict[str, Any]:
        """
        Generates RFC 6962 Audit Inclusion Proof (audit path) for the specified leaf index.
        """
        if leaf_index < 0 or leaf_index >= len(self.leaf_hashes):
            raise IndexError(f"Leaf index {leaf_index} out of bounds (total leaves: {len(self.leaf_hashes)})")

        audit_path: List[Dict[str, str]] = []
        idx = leaf_index

        for level_idx in range(len(self.levels) - 1):
            level = self.levels[level_idx]
            is_right_child = (idx % 2 == 1)
            sibling_idx = idx - 1 if is_right_child else idx + 1

            if sibling_idx < len(level):
                sibling_hash = level[sibling_idx]
            else:
                sibling_hash = level[idx]  # Odd leaf duplicated

            audit_path.append({
                "direction": "LEFT" if is_right_child else "RIGHT",
                "sibling_hash": sibling_hash
            })
            idx = idx // 2

        return {
            "leaf_index": leaf_index,
            "leaf_data": self.raw_leaves[leaf_index] if leaf_index < len(self.raw_leaves) else "",
            "leaf_hash": self.leaf_hashes[leaf_index],
            "merkle_root": self.root_hash,
            "tree_size": len(self.leaf_hashes),
            "audit_path": audit_path
        }

    def sign_root_snapshot(
        self,
        signer: Optional[HybridPQCMerkleSigner] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Signs this tree's RFC 6962 Merkle root snapshot using FIPS-205 WOTS+ Merkle + Ed25519."""
        snapshot: Dict[str, Any] = dict(metadata) if metadata else {}
        snapshot.setdefault("schema_version", "audit-merkle-snapshot-v1")
        snapshot["merkle_root"] = self.root_hash
        snapshot["tree_size"] = len(self.leaf_hashes)
        snapshot.setdefault("total_events", len(self.raw_leaves))
        snapshot.setdefault("snapshot_timestamp", round(time.time(), 6))
        return sign_merkle_root_snapshot(snapshot, signer=signer)


def canonicalize_audit_event_leaf(event: Dict[str, Any]) -> str:
    """Produces a deterministic canonical JSON leaf string for an audit ledger event."""
    canonical_record = {
        "sequence_id": event.get("sequence_id"),
        "event_id": event.get("event_id"),
        "trace_id": event.get("trace_id"),
        "timestamp": event.get("timestamp"),
        "merchant_id": event.get("merchant_id"),
        "payment_id": event.get("payment_id"),
        "event_type": event.get("event_type"),
        "failure_class": event.get("failure_class"),
        "decision": event.get("decision", {}),
        "policy_verdict": event.get("policy_verdict"),
        "action_taken": event.get("action_taken"),
        "gateway_result": event.get("gateway_result", {}),
        "prev_hash": event.get("prev_hash"),
        "current_hash": event.get("current_hash"),
    }
    return json.dumps(
        canonical_record,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=True,
    )


def build_merkle_root_snapshot(
    events: List[Dict[str, Any]],
    merchant_id: Optional[str] = None,
    latest_head_hash: Optional[str] = None,
    ledger_valid: bool = True,
    snapshot_timestamp: Optional[float] = None,
) -> Dict[str, Any]:
    """Builds a deterministic RFC 6962 Merkle tree snapshot from audit events."""
    ordered_events = sorted(
        events,
        key=lambda evt: (evt.get("sequence_id") is None, evt.get("sequence_id", 0)),
    )
    leaves = [canonicalize_audit_event_leaf(evt) for evt in ordered_events]
    tree = CompactMerkleTree(leaves)
    ts = snapshot_timestamp if snapshot_timestamp is not None else time.time()
    head_hash = (
        latest_head_hash
        or (ordered_events[-1].get("current_hash") if ordered_events else None)
        or ("0" * 64)
    )
    return {
        "schema_version": "audit-merkle-snapshot-v1",
        "merkle_root": tree.root_hash,
        "tree_size": len(tree.leaf_hashes),
        "total_events": len(ordered_events),
        "first_sequence_id": ordered_events[0].get("sequence_id", 0) if ordered_events else 0,
        "latest_sequence_id": ordered_events[-1].get("sequence_id", 0) if ordered_events else 0,
        "latest_head_hash": head_hash,
        "merchant_id": merchant_id,
        "ledger_valid": bool(ledger_valid),
        "snapshot_timestamp": round(float(ts), 6),
    }


def sign_merkle_root_snapshot(
    snapshot: Dict[str, Any],
    signer: Optional[HybridPQCMerkleSigner] = None,
) -> Dict[str, Any]:
    """Signs a Merkle root snapshot with FIPS-205 WOTS+ Merkle + Ed25519 hybrid signature."""
    if signer is not None:
        return signer.sign_merkle_snapshot(snapshot)
    return _default_merkle_keyring.sign_snapshot(snapshot)


def verify_signed_merkle_root_snapshot(
    signed_bundle: Dict[str, Any],
    trusted_public_key: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verifies a hybrid PQC + Ed25519 signed Merkle root snapshot offline."""
    return verify_hybrid_pqc_merkle_signature(
        signed_bundle,
        trusted_public_key=trusted_public_key,
    )


def verify_signed_merkle_root_offline(
    signed_bundle: Dict[str, Any],
    trusted_public_key: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """Tuple-returning wrapper matching verify_merkle_inclusion_proof semantics."""
    result = verify_signed_merkle_root_snapshot(
        signed_bundle,
        trusted_public_key=trusted_public_key,
    )
    if result["valid"]:
        return (
            True,
            f"Hybrid PQC Merkle + Ed25519 signature verified for root {result['audit_merkle_root'][:16]}...",
        )
    return False, str(result.get("failure_reason") or "Signed Merkle root verification failed")


def verify_merkle_inclusion_proof(proof: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Standalone Cryptographic Verification function.
    Validates that leaf_data is provably included in merkle_root without database lookups.
    """
    try:
        leaf_data = proof.get("leaf_data", "")
        leaf_hash = proof.get("leaf_hash", "")
        expected_root = proof.get("merkle_root", "")
        audit_path = proof.get("audit_path", [])

        # Step 1: Recompute leaf hash if leaf data is provided
        if leaf_data:
            computed_leaf = hash_leaf(leaf_data)
            if computed_leaf != leaf_hash:
                return False, f"Leaf hash mismatch: computed {computed_leaf} != claimed {leaf_hash}"

        # Step 2: Climb the audit path
        current_hash = leaf_hash
        for step in audit_path:
            direction = step.get("direction", "RIGHT")
            sibling = step.get("sibling_hash", "")
            if direction == "LEFT":
                current_hash = hash_children(sibling, current_hash)
            else:
                current_hash = hash_children(current_hash, sibling)

        # Step 3: Compare with Merkle Root
        if current_hash.lower() == expected_root.lower():
            return True, f"Cryptographic proof verified! Leaf is unconditionally anchored to Root {expected_root[:16]}..."
        else:
            return False, f"Root hash mismatch: computed {current_hash} != expected {expected_root}"

    except Exception as e:
        return False, f"Verification failed with exception: {str(e)}"
