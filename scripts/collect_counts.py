#!/usr/bin/env python3
"""Derive the counts the site quotes, from the code that owns them.

Writes frontend/data/counts.json. Nothing here is typed in by hand: each
number is counted from a file that would have to change for the number to
change, so a page cannot drift from the code again.

Run: python scripts/collect_counts.py
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def exploit_vectors() -> int:
    """Test functions in the adversarial suite: one per attack vector."""
    src = (ROOT / "tests" / "test_adversarial.py").read_text(encoding="utf-8")
    return len(re.findall(r"^(?:async )?def test_", src, flags=re.M))


def bank_error_codes() -> int:
    """Keys of DiagnosticEngine.ERROR_CODE_MAP, the grounded error catalog."""
    src = (ROOT / "backend" / "app" / "diagnostic_engine.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "DiagnosticEngine":
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    if item.target.id == "ERROR_CODE_MAP" and isinstance(item.value, ast.Dict):
                        return sum(1 for k in item.value.keys if isinstance(k, ast.Constant))
                if isinstance(item, ast.Assign):
                    targets = [t.id for t in item.targets if isinstance(t, ast.Name)]
                    if "ERROR_CODE_MAP" in targets and isinstance(item.value, ast.Dict):
                        return sum(1 for k in item.value.keys if isinstance(k, ast.Constant))
    raise SystemExit("ERROR_CODE_MAP not found")


def failure_classes() -> int:
    """Keys of DiagnosticEngine.CLASS_PROTOTYPES: the failure taxonomy the engine uses."""
    src = (ROOT / "backend" / "app" / "diagnostic_engine.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            target = None
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                target = item.target.id
            elif isinstance(item, ast.Assign):
                names = [t.id for t in item.targets if isinstance(t, ast.Name)]
                target = names[0] if names else None
            if target == "CLASS_PROTOTYPES" and isinstance(item.value, ast.Dict):
                return sum(1 for k in item.value.keys if isinstance(k, ast.Constant))
    raise SystemExit("CLASS_PROTOTYPES not found")


def knowledge_pages() -> int:
    """Standalone knowledge pages the site publishes."""
    return len(list((ROOT / "frontend" / "pages").glob("*.html")))


def main() -> None:
    counts = {
        "exploit_vectors": exploit_vectors(),
        "bank_error_codes": bank_error_codes(),
        "failure_classes": failure_classes(),
        "knowledge_pages": knowledge_pages(),
    }
    out = ROOT / "frontend" / "data" / "counts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
