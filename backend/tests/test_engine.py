from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

def test_matched_scenario_approves():
    r = client.post("/api/analyze/scenario/matched")
    assert r.status_code == 200
    assert r.json()["decision"] == "APPROVE"

def test_amount_mismatch_escalates():
    r = client.post("/api/analyze/scenario/mismatch")
    assert r.status_code == 200
    assert r.json()["decision"] == "ESCALATE"
    assert any(c["type"] == "AMOUNT_MISMATCH" for c in r.json()["conflicts"])

def test_missing_po_requests_evidence():
    r = client.post("/api/analyze/scenario/missing_po")
    assert r.status_code == 200
    assert r.json()["decision"] == "REQUEST_EVIDENCE"

def test_audit_chain_detects_tampering():
    client.post("/api/analyze/scenario/matched")
    assert client.get("/api/audit/verify").json()["valid"] is True
    r = client.post("/api/demo/tamper").json()
    assert r["tampered_copy_verification"]["valid"] is False      # tampering is detected on the copy
    assert client.get("/api/audit/verify").json()["valid"] is True  # real chain untouched


def test_invoice_pdf_field_extraction_patterns():
    from app.document_extraction import extract_fields
    text = "Vendor: ACME Industries\nInvoice No: INV-2026-001\nPO Reference: PO-9001\nGrand Total: INR 12,500.00"
    result = extract_fields(text, "invoice", "UPLOAD-INV")
    assert result["vendor"] == "ACME Industries"
    assert result["document_number"] == "INV-2026-001"
    assert result["purchase_order"] == "PO-9001"
    assert result["amount"] == 12500.0


def test_purchase_order_pdf_field_extraction_patterns():
    from app.document_extraction import extract_fields
    text = "Supplier: ACME Industries\nPurchase Order No: PO-9001\nTotal Amount: INR 12,500.00"
    result = extract_fields(text, "purchase_order", "UPLOAD-PO")
    assert result["vendor"] == "ACME Industries"
    assert result["document_number"] == "PO-9001"
    assert result["amount"] == 12500.0
