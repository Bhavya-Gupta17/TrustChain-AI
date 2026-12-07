from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app

ROOT = Path(__file__).resolve().parents[2] / "sample_data" / "pdf_demo"
client = TestClient(app)

def test_three_way_upload_with_optional_vendor_master():
    files = {
        "invoice_pdf": ("invoice.pdf", (ROOT / "demo_invoice.pdf").read_bytes(), "application/pdf"),
        "purchase_order_pdf": ("po.pdf", (ROOT / "demo_purchase_order.pdf").read_bytes(), "application/pdf"),
        "goods_receipt_pdf": ("gr.pdf", (ROOT / "demo_goods_receipt.pdf").read_bytes(), "application/pdf"),
        "vendor_record_pdf": ("vendor.pdf", (ROOT / "demo_vendor_master.pdf").read_bytes(), "application/pdf"),
    }
    response = client.post("/api/documents/analyze-three-way", files=files, data={"case_name":"API integration test", "tolerance_percent":"0"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["decision"] == "ESCALATE"
    assert result["document_extraction"]["workflow"] == "three-way-match"
    assert "vendor_record" in result["document_extraction"]["extracted"]
    assert any(c["type"] == "AMOUNT_MISMATCH" for c in result["conflicts"])
