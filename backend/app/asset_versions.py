"""Content-hashed cache busting for the static assets referenced from HTML.

Browsers keep a static file until its URL changes. Rewriting every /static/
reference in the HTML we serve with a short digest of that file's bytes gives
each build a new URL for exactly the files that changed, so a returning visitor
cannot be served a stale bundle while an unchanged file keeps its cached copy.
"""

import hashlib
import os
import re
from typing import Dict, Optional, Tuple

_ASSET_REF = re.compile(r"(?P<path>/static/[A-Za-z0-9_./\-]+)(?:\?v=[A-Za-z0-9._\-]*)?")

# (absolute path, mtime, size) -> digest, so the digest is recomputed only when
# the file on disk actually changes.
_digests: Dict[Tuple[str, float, int], str] = {}


def asset_digest(asset_path: str, frontend_dir: str) -> Optional[str]:
    """Return a short content digest for a /static/... URL, or None if absent."""
    if not asset_path.startswith("/static/"):
        return None
    relative = asset_path[len("/static/"):]
    full_path = os.path.join(frontend_dir, relative)
    try:
        stat = os.stat(full_path)
    except OSError:
        return None
    key = (full_path, stat.st_mtime, stat.st_size)
    cached = _digests.get(key)
    if cached is not None:
        return cached
    hasher = hashlib.sha256()
    with open(full_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()[:10]
    _digests[key] = digest
    return digest


def stamp_asset_versions(html: str, frontend_dir: str) -> str:
    """Rewrite every /static/ reference in `html` to carry its content digest."""

    def _replace(match: "re.Match[str]") -> str:
        path = match.group("path")
        digest = asset_digest(path, frontend_dir)
        if digest is None:
            return match.group(0)
        return f"{path}?v={digest}"

    return _ASSET_REF.sub(_replace, html)
