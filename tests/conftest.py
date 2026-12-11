"""Pytest global fixtures to ensure clean SQLite connection and daemon lifecycle teardown."""

import os
import pytest

os.environ.setdefault("OMNIREVIVE_DISABLE_DAEMONS", "1")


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
