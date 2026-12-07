from app.document_extraction import extract_fields
from app.engine import analyze_case
from app.schemas import AnalyzeRequest

def test_goods_receipt_quantity_extraction():
    record = extract_fields("Vendor: ACME Industries\nGoods Receipt No: GRN-9001\nReceived quantity: 10", "goods_receipt", "GR-1")
    assert record["source_type"] == "goods_receipt"
    assert record["received_quantity"] == 10

def test_three_way_match_detects_amount_mismatch_and_quantity_passes():
    invoice = {"source_id":"INV-1", "source_type":"invoice", "vendor":"ACME Industries", "amount":13200, "currency":"INR", "purchase_order":"PO-9001"}
    po = {"source_id":"PO-1", "source_type":"purchase_order", "vendor":"ACME Industries", "document_number":"PO-9001", "amount":12500, "currency":"INR", "quantity":10}
    gr = {"source_id":"GR-1", "source_type":"goods_receipt", "vendor":"ACME Industries", "document_number":"GRN-9001", "received_quantity":10}
    result = analyze_case(AnalyzeRequest(case_name="test", invoice=invoice, purchase_order=po, goods_receipt=gr, vendor_record={"source_id":"VM-1", "source_type":"vendor_record", "vendor":"ACME Industries"}))
    checks = {c["rule_id"]: c["result"] for c in result["policy_checks"]}
    assert checks["QUANTITY_RECEIVED"] == "PASSED"
    assert result["decision"] == "ESCALATE"
    assert any(c["type"] == "AMOUNT_MISMATCH" for c in result["conflicts"])

def test_vendor_master_record_is_accepted_by_engine():
    invoice = {"source_id":"INV-2", "source_type":"invoice", "vendor":"ACME Industries", "amount":100, "currency":"INR"}
    po = {"source_id":"PO-2", "source_type":"purchase_order", "vendor":"ACME Industries", "document_number":"PO-2", "amount":100, "currency":"INR", "quantity":2}
    gr = {"source_id":"GR-2", "source_type":"goods_receipt", "vendor":"ACME Industries", "received_quantity":2}
    vendor = {"source_id":"VM-2", "source_type":"vendor_record", "vendor":"ACME Industries", "document_number":"VEND-2"}
    result = analyze_case(AnalyzeRequest(case_name="complete", invoice=invoice, purchase_order=po, goods_receipt=gr, vendor_record=vendor))
    checks = {c["rule_id"]: c["result"] for c in result["policy_checks"]}
    assert checks["VENDOR_RECORD_PRESENT"] == "PASSED"
    assert result["decision"] == "APPROVE"
