"""A JS module import's ?v= must be the content digest of the file it imports.

The HTML-level cache buster rewrites /static/ references in HTML only, so an
import written inside a .js file carries whatever version string a person typed.
On 28 December 2026 a fixed ?v=2.1.1 meant a returning browser kept the old
module while the server served the new one. This test makes the stamp impossible
to forget: edit a module and the suite tells you to re-run the script.
"""

import hashlib
import os
import re

FRONTEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
IMPORT = re.compile(r'from\s+"(\.{1,2}/[^"]+\.js)(?:\?v=([^"]*))?"')


def _digest(path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()[:10]


def _imports():
    for root, _dirs, files in os.walk(FRONTEND):
        for name in files:
            if not name.endswith(".js"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for match in IMPORT.finditer(text):
                spec, stamp = match.group(1), match.group(2)
                target = os.path.normpath(os.path.join(root, spec))
                if os.path.isfile(target):
                    yield path, spec, stamp, target


def test_every_relative_js_import_is_content_stamped():
    stale = []
    for source, spec, stamp, target in _imports():
        expected = _digest(target)
        if stamp != expected:
            stale.append(
                f"{os.path.relpath(source, FRONTEND)} imports {spec}?v={stamp} "
                f"but {spec} hashes to {expected}"
            )
    assert not stale, (
        "stale JS module version stamps; run python scripts/stamp_js_module_versions.py:\n  "
        + "\n  ".join(stale)
    )
