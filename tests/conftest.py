"""Pytest global fixtures to ensure clean SQLite connection and daemon lifecycle teardown."""

import os
import tempfile

import pytest

os.environ.setdefault("OMNIREVIVE_DISABLE_DAEMONS", "1")

# The suite must not write into the repository. The newest benchmark summary is
# written beside the SQLite database, and with the default relative path that is
# the working directory, so a local run left latest_benchmark.json in the repo
# and the next run answered two contract tests differently than CI's fresh
# checkout does. Pointing the database at a scratch directory keeps both files
# out of the tree.
# One directory per pytest process, so every run starts from an empty database
# exactly as CI's fresh checkout does. A shared directory carried the previous
# run's ledger and benchmark summary into the next run, and two contract tests
# answered differently the second time.
_TEST_DB_DIR = os.path.join(tempfile.gettempdir(), "omnirevive_test_suite", f"run-{os.getpid()}")
os.makedirs(_TEST_DB_DIR, exist_ok=True)
os.environ.setdefault("DATABASE_PATH", os.path.join(_TEST_DB_DIR, "recovery_audit.db"))


@pytest.fixture(autouse=True)
def gate_off_for_the_general_suite(monkeypatch):
    """Run the general suite with the route gate switched off.

    The gate itself is tested with the flag on in tests/test_gated_routes.py,
    which flips it back. Keeping it off here means the hundreds of existing
    tests that call dispatch, approve and rebalance routes exercise the
    behaviour behind the gate rather than the gate on every call.
    """
    from backend.app.config import settings

    monkeypatch.setattr(settings, "REQUIRE_DEMO_SESSION", False, raising=False)
    yield


@pytest.fixture(autouse=True, scope="session")
def cleanup_db_connections_after_session():
    yield
    try:
        from backend.app.security import close_all_db_connections, idempotency_store
        if getattr(idempotency_store, "redis_client", None):
            try:
                idempotency_store.redis_client.close()
            except Exception:
                pass
        close_all_db_connections()
    except Exception:
        pass
