from .schemas import AnalyzeRequest, DocumentRecord

def doc(source_id, source_type, **kwargs):
    return DocumentRecord(source_id=source_id, source_type=source_type, source_locator=f"{source_id}.pdf", **kwargs)

def scenarios():
    return [
        {
            "id": "matched",
            "name": "Matched invoice",
            "description": "All required records agree.",
            "payload": AnalyzeRequest(
                case_name="Matched invoice — ACME Industries",
                invoice=doc("INV-DOC-001", "invoice", vendor="ACME Industries", document_number="INV-2041", amount=80000, currency="INR", quantity=100, invoice_id="INV-2041", purchase_order="PO-1092", date="2026-12-01"),
                purchase_order=doc("PO-DOC-001", "purchase_order", vendor="ACME Industries", document_number="PO-1092", amount=80000, currency="INR", quantity=100, purchase_order="PO-1092", date="2026-11-20"),
                goods_receipt=doc("GR-DOC-001", "goods_receipt", vendor="ACME Industries", document_number="GR-771", quantity=100, received_quantity=100, purchase_order="PO-1092", date="2026-11-29"),
                vendor_record=doc("VENDOR-DOC-001", "vendor_record", vendor="ACME Industries", document_number="V-001")
            ).model_dump()
        },
        {
            "id": "mismatch",
            "name": "Amount mismatch",
            "description": "Invoice amount is higher than the purchase order.",
            "payload": AnalyzeRequest(
                case_name="Amount mismatch — ACME Industries",
                invoice=doc("INV-DOC-002", "invoice", vendor="ACME Industries", document_number="INV-2042", amount=85000, currency="INR", quantity=100, invoice_id="INV-2042", purchase_order="PO-1092"),
                purchase_order=doc("PO-DOC-002", "purchase_order", vendor="ACME Industries", document_number="PO-1092", amount=80000, currency="INR", quantity=100, purchase_order="PO-1092"),
                goods_receipt=doc("GR-DOC-002", "goods_receipt", vendor="ACME Industries", document_number="GR-772", quantity=100, received_quantity=100, purchase_order="PO-1092"),
                vendor_record=doc("VENDOR-DOC-002", "vendor_record", vendor="ACME Industries", document_number="V-001")
            ).model_dump()
        },
        {
            "id": "missing_po",
            "name": "Missing purchase order",
            "description": "Invoice exists but mandatory purchase order evidence is absent.",
            "payload": AnalyzeRequest(
                case_name="Missing purchase order — Northstar Supplies",
                invoice=doc("INV-DOC-003", "invoice", vendor="Northstar Supplies", document_number="NS-991", amount=42500, currency="INR", quantity=50, invoice_id="NS-991", purchase_order="PO-404"),
                goods_receipt=doc("GR-DOC-003", "goods_receipt", vendor="Northstar Supplies", document_number="GR-902", quantity=50, received_quantity=50, purchase_order="PO-404"),
                vendor_record=doc("VENDOR-DOC-003", "vendor_record", vendor="Northstar Supplies", document_number="V-002")
            ).model_dump()
        },
        {
            "id": "vendor_conflict",
            "name": "Vendor identity conflict",
            "description": "Invoice vendor differs from the PO vendor.",
            "payload": AnalyzeRequest(
                case_name="Vendor identity conflict",
                invoice=doc("INV-DOC-004", "invoice", vendor="ACME Industries", document_number="INV-2044", amount=22000, currency="INR", quantity=20, invoice_id="INV-2044", purchase_order="PO-201"),
                purchase_order=doc("PO-DOC-004", "purchase_order", vendor="Acmé Industrial Ltd", document_number="PO-201", amount=22000, currency="INR", quantity=20, purchase_order="PO-201"),
                goods_receipt=doc("GR-DOC-004", "goods_receipt", vendor="ACME Industries", document_number="GR-774", quantity=20, received_quantity=20, purchase_order="PO-201"),
                vendor_record=doc("VENDOR-DOC-004", "vendor_record", vendor="ACME Industries", document_number="V-001")
            ).model_dump()
        },
        {
            "id": "small_drift",
            "name": "Small amount difference (1.2%)",
            "description": "Invoice is slightly above the PO. Demonstrates learning that tiny differences are usually accepted.",
            "payload": AnalyzeRequest(
                case_name="Small drift — Kaveri Packaging",
                invoice=doc("INV-DOC-005", "invoice", vendor="Kaveri Packaging", document_number="KP-5001", amount=25300, currency="INR", quantity=50, invoice_id="KP-5001", purchase_order="PO-505"),
                purchase_order=doc("PO-DOC-005", "purchase_order", vendor="Kaveri Packaging", document_number="PO-505", amount=25000, currency="INR", quantity=50, purchase_order="PO-505"),
                goods_receipt=doc("GR-DOC-005", "goods_receipt", vendor="Kaveri Packaging", document_number="GR-905", quantity=50, received_quantity=50, purchase_order="PO-505"),
                vendor_record=doc("VENDOR-DOC-005", "vendor_record", vendor="Kaveri Packaging", document_number="V-005")
            ).model_dump()
        },
        {
            "id": "duplicate",
            "name": "Duplicate invoice resubmission",
            "description": "INV-2041 was already approved; the vendor submits it again. Expect REJECT.",
            "payload": AnalyzeRequest(
                case_name="Duplicate resubmission — ACME Industries",
                invoice=doc("INV-DOC-006", "invoice", vendor="ACME Industries", document_number="INV-2041", amount=80000, currency="INR", quantity=100, invoice_id="INV-2041", purchase_order="PO-1092"),
                purchase_order=doc("PO-DOC-006", "purchase_order", vendor="ACME Industries", document_number="PO-1092", amount=80000, currency="INR", quantity=100, purchase_order="PO-1092"),
                goods_receipt=doc("GR-DOC-006", "goods_receipt", vendor="ACME Industries", document_number="GR-771", quantity=100, received_quantity=100, purchase_order="PO-1092"),
                vendor_record=doc("VENDOR-DOC-006", "vendor_record", vendor="ACME Industries", document_number="V-001")
            ).model_dump()
        },
        {
            "id": "ocr_low_conf",
            "name": "Scanned invoice, amount mis-read",
            "description": "OCR read ₹1,28,000 instead of ₹80,000. Demonstrates extraction uncertainty and error attribution.",
            "payload": AnalyzeRequest(
                case_name="OCR misread — Northstar Supplies",
                invoice=doc("INV-DOC-007", "invoice", vendor="Northstar Supplies", document_number="NS-1207", amount=128000, currency="INR", quantity=100, invoice_id="NS-1207", purchase_order="PO-707",
                            field_confidence={"vendor": .80, "amount": .60, "quantity": .80, "purchase_order": .80}, field_snippets={"amount": "Total 1,28,000 (low-contrast scan)"}, extraction_method="ocr"),
                purchase_order=doc("PO-DOC-007", "purchase_order", vendor="Northstar Supplies", document_number="PO-707", amount=80000, currency="INR", quantity=100, purchase_order="PO-707"),
                goods_receipt=doc("GR-DOC-007", "goods_receipt", vendor="Northstar Supplies", document_number="GR-907", quantity=100, received_quantity=100, purchase_order="PO-707"),
                vendor_record=doc("VENDOR-DOC-007", "vendor_record", vendor="Northstar Supplies", document_number="V-002")
            ).model_dump()
        }
    ]
