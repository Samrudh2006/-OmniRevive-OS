"""CI must have what a local machine may lack.

The voice tests skip when the speech engine is missing, which is honest locally
and would be a silent hole in CI. This asserts the engine is present wherever CI
runs, so a skip cannot hide a broken build: if CI loses the dependency, this
fails instead of the suite going quietly green.
"""

import os

import pytest

from tests.support_dependencies import SPEECH_ENGINE_MISSING, speech_engine_available


def test_the_speech_engine_is_present_where_ci_runs():
    if not os.environ.get("CI"):
        pytest.skip("CI-only guard: it asserts that CI has the dependency a local machine may lack")
    assert speech_engine_available(), (
        "CI is supposed to install the speech engine, and the voice tests skip without it. "
        + SPEECH_ENGINE_MISSING
    )
