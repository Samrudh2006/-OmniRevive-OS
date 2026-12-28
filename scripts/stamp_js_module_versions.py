"""Stamp every relative JS import with the content digest of the file it imports.

Browsers keep a module until its URL changes, and the HTML-level cache buster in
backend/app/asset_versions.py rewrites /static/ references in HTML only: an
import written inside a .js file keeps whatever version string a person typed.
On 28 December 2026 that bit us twice in one day, once here and once in another
project, because a returning browser kept an old module while the server served
the new one.

This rewrites each relative import's `?v=` to the first ten characters of the
target file's SHA-256, so the URL changes exactly when the file does. Run it
after editing a frontend module; tests/test_js_module_versions.py fails when a
stamp is stale, so it cannot be forgotten.
"""

import hashlib
import os
import re
import sys

FRONTEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
IMPORT = re.compile(r'(from\s+")(\.{1,2}/[^"]+\.js)(\?v=[^"]*)?(")')


def digest(path: str) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()[:10]


def rewrite(text: str, source_path: str) -> str:
    def _replace(match: "re.Match[str]") -> str:
        spec = match.group(2)
        target = os.path.normpath(os.path.join(os.path.dirname(source_path), spec))
        if not os.path.isfile(target):
            return match.group(0)
        return f"{match.group(1)}{spec}?v={digest(target)}{match.group(4)}"

    return IMPORT.sub(_replace, text)


def main() -> int:
    """Stamp until nothing changes: restamping a module changes its own digest,
    which changes the stamps of everything that imports it."""
    total = 0
    for pass_number in range(1, 11):
        changed = 0
        for root, _dirs, files in os.walk(FRONTEND):
            for name in files:
                if not name.endswith(".js"):
                    continue
                path = os.path.join(root, name)
                with open(path, encoding="utf-8") as handle:
                    original = handle.read()
                updated = rewrite(original, path)
                if updated != original:
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(updated)
                    changed += 1
        total += changed
        print(f"pass {pass_number}: {changed} file(s) updated")
        if changed == 0:
            break
    print(f"{total} file(s) updated in total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
