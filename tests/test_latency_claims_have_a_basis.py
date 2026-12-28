"""A "sub-50ms" figure appears in the landing copy, the structured data search
engines read, a gateway spec label and the feature-detail overview. Nothing on
this deployment measures a 50ms loop: the console reports mean decision latency
as "n/a over 0 pipeline runs". Each occurrence therefore has to carry its basis
on the same line, so the figure is never read as a measurement.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = [ROOT / "frontend" / "index.html", ROOT / "frontend" / "js", ROOT / "frontend" / "components"]

PATTERN = re.compile(r"sub-?50\s?ms", re.I)


def _files():
    for target in SCAN:
        if target.is_file():
            yield target
        else:
            for path in sorted(target.glob("*.js")):
                if "node_modules" not in str(path):
                    yield path


def test_every_sub_50ms_claim_states_that_it_is_a_target():
    offenders = []
    seen = 0
    for path in _files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if PATTERN.search(line):
                seen += 1
                if "target" not in line.lower():
                    offenders.append(f"{path.relative_to(ROOT)}:{number}")
    assert seen, "the claim disappeared; this test would then guard nothing"
    assert not offenders, "sub-50ms stated as fact at: " + ", ".join(offenders)
