"""One main landmark per page, and a working skip link for keyboard users."""
import re
from pathlib import Path

INDEX = Path("frontend/index.html")


def test_exactly_one_main_landmark():
    html = INDEX.read_text()
    assert len(re.findall(r"<main\b", html)) == 1
    assert len(re.findall(r"</main>", html)) == 1


def test_skip_link_targets_the_main_landmark():
    html = INDEX.read_text()
    link = re.search(r'<a href="#([a-z0-9-]+)" id="skip-to-content"', html)
    assert link, "no skip link"
    assert f'id="{link.group(1)}"' in html
    assert re.search(r'<main[^>]*id="' + link.group(1) + '"', html), "skip target is not the main landmark"


def test_console_pane_is_not_a_second_main():
    html = INDEX.read_text()
    assert 'id="main-content-view"' in html
    assert not re.search(r'<main[^>]*id="main-content-view"', html)
