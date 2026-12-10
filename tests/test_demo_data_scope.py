"""Fictional data is scoped: one sandbox id, readable only where it belongs."""
import uuid

from fastapi.testclient import TestClient

from backend.app.b2b.invoice_store import DEMO_INVOICE_IDS, InvoiceStore
from backend.app.main import app
from backend.app.config import settings

client = TestClient(app)


def test_a_fresh_store_holds_nothing(tmp_path):
    store = InvoiceStore(db_path=str(tmp_path / f"fresh_{uuid.uuid4().hex[:6]}.db"))
    assert store.get_invoice("inv_enterprise_998") is None
    assert store.get_invoice("inv_anything_else") is None


def test_only_the_sandbox_id_can_be_materialised(tmp_path):
    store = InvoiceStore(db_path=str(tmp_path / f"scope_{uuid.uuid4().hex[:6]}.db"))
    assert store.ensure_demo_invoice("inv_does_not_exist") is None
    assert store.get_invoice("inv_does_not_exist") is None
    made = store.ensure_demo_invoice(DEMO_INVOICE_IDS[0])
    assert made is not None and made.invoice_id == DEMO_INVOICE_IDS[0]


def test_sandbox_invoice_is_readable_without_a_credential():
    assert settings.SAFE_DEMO_MODE is True
    response = client.get(f"/api/v1/invoices/{DEMO_INVOICE_IDS[0]}")
    assert response.status_code == 200
    assert response.json()["data"]["invoice_id"] == DEMO_INVOICE_IDS[0]


def test_any_other_invoice_id_needs_a_credential():
    anonymous = client.get("/api/v1/invoices/inv_real_customer_12345")
    assert anonymous.status_code == 401
    wrong = client.get("/api/v1/invoices/inv_real_customer_12345", headers={"X-API-Key": "not-the-key"})
    assert wrong.status_code == 403
    with_key = client.get("/api/v1/invoices/inv_real_customer_12345", headers={"X-API-Key": settings.API_AUTH_KEY})
    assert with_key.status_code == 404  # authenticated, and the id genuinely does not exist


def test_session_reads_follow_the_same_scope():
    assert client.get(f"/api/v1/b2b/session/{DEMO_INVOICE_IDS[0]}/state").status_code == 200
    assert client.get("/api/v1/b2b/session/inv_real_customer_12345/state").status_code == 401
    assert client.get(f"/api/v1/b2b/session/{DEMO_INVOICE_IDS[0]}/history").status_code == 200
    assert client.get("/api/v1/b2b/session/inv_real_customer_12345/history").status_code == 401
