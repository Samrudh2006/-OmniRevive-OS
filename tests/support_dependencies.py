"""Optional dependencies a test may need, and how to say they are missing.

A test that fails because this machine lacks a package is noise that trains
people to ignore red runs. A test that skips without saying what is missing is
the same noise with better manners. So: name the missing thing, skip locally,
and let CI assert the thing is present, because CI is the environment that is
supposed to have it.
"""


def speech_engine_available() -> bool:
    """True when the bundled eSpeak NG library the voice routes use is installed."""
    try:
        import espeakng_loader  # noqa: F401
    except Exception:
        return False
    return True


SPEECH_ENGINE_MISSING = (
    "local speech engine unavailable: the espeakng_loader package (bundled eSpeak NG) is not "
    "installed here, so /api/v1/b2b/voice/synthesize answers 503. CI installs it and asserts it "
    "is present, so these tests run there."
)
