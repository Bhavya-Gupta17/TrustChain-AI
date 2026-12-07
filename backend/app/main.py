from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
import os
from .schemas import AnalyzeRequest, FeedbackRequest
from .scenarios import scenarios
from .store import decisions, feedback, audit_log, connect
from .document_extraction import pdf_to_text_ex, extract_fields, enrich_with_optional_llm, ocr_available
from .pipeline import run_analysis, apply_feedback, FeedbackError
from .learning import learner, calibration_report, GATE_THRESHOLD
from .trace import build_trace, build_graph
from .simulation import simulate_history

DEMO_MODE = os.getenv("VERITAS_DEMO_MODE", "1") == "1"

app = FastAPI(title="TrustChain AI / VERITAS", version="2.0.0", description="Self-auditing AI decision engine: evidence graph, calibrated confidence, outcome learning, error attribution")
app.add_middleware(
    CORSMiddleware,
    # Vite may choose 5174 (or another port) when its default port is busy.
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

@app.get("/api/health")
def health():
    from .store import DB_PATH, connect
    try:
        with connect() as con:
            con.execute("SELECT 1").fetchone()
        db = "connected"
    except Exception:
        db = "unavailable"
    return {"status": "ok" if db == "connected" else "degraded", "service": "veritas-ai", "database": db, "storage": "sqlite-persistent"}

@app.get("/api/scenarios")
def get_scenarios():
    return [{"id": s["id"], "name": s["name"], "description": s["description"]} for s in scenarios()]

@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    return run_analysis(req)


@app.post("/api/analyze/scenario/{scenario_id}")
def analyze_scenario(scenario_id: str):
    match = next((s for s in scenarios() if s["id"] == scenario_id), None)
    if not match:
        raise HTTPException(404, "Scenario not found")
    req = AnalyzeRequest.model_validate(match["payload"])
    prerequisite = None
    if scenario_id == "duplicate":
        # The duplicate scenario needs the original invoice to have been approved first.
        inv = req.invoice
        approved = any(d["decision"] == "APPROVE" and ((d.get("inputs") or {}).get("invoice") or {}).get("document_number") == inv.document_number for d in decisions.values())
        if not approved:
            first = next(s for s in scenarios() if s["id"] == "matched")
            prior = AnalyzeRequest.model_validate(first["payload"]); prior.check_duplicates = False
            prerequisite = run_analysis(prior)["decision_id"]
    else:
        req.check_duplicates = False   # repeated demo clicks must not look like duplicate invoices
    result = run_analysis(req)
    if prerequisite:
        result["prerequisite_decision_id"] = prerequisite
    return result


def _extract(upload_bytes, kind, source_id):
    text, method, sha = pdf_to_text_ex(upload_bytes)
    record = extract_fields(text, kind, source_id, method=method, file_sha256=sha)
    record, llm_note = enrich_with_optional_llm(record, text, kind)
    return record, f"{method} + {llm_note}"


@app.post("/api/documents/analyze")
async def analyze_uploaded_documents(
    invoice_pdf: UploadFile = File(...),
    purchase_order_pdf: UploadFile = File(...),
    case_name: str = Form("Uploaded procurement case"),
    tolerance_percent: float = Form(0.0),
):
    """Two-document variant (invoice + PO). The goods receipt will be reported as missing."""
    try:
        for up, label in ((invoice_pdf, "Invoice"), (purchase_order_pdf, "Purchase order")):
            if up.content_type not in ("application/pdf", "application/octet-stream"):
                raise HTTPException(415, f"{label} must be a PDF")
        invoice, m1 = _extract(await invoice_pdf.read(), "invoice", "UPLOAD-INV")
        po, m2 = _extract(await purchase_order_pdf.read(), "purchase_order", "UPLOAD-PO")
        if invoice["amount"] is None or po["amount"] is None:
            raise ValueError("Could not confidently extract a total amount from both PDFs. Check that each document contains a labelled total amount.")
        if not invoice["vendor"] or not po["vendor"]:
            raise ValueError("Could not extract vendor/supplier from both PDFs. Include a labelled 'Vendor:' or 'Supplier:' field.")
        req = AnalyzeRequest(case_name=case_name, invoice=invoice, purchase_order=po, tolerance_percent=tolerance_percent)
        clean = lambda r: {k: v for k, v in r.items() if k != "raw_text"}
        extraction = {"workflow": "two-way-match", "ocr_enabled": ocr_available(), "extraction_methods": {"invoice": m1, "purchase_order": m2},
                      "filenames": {"invoice": invoice_pdf.filename, "purchase_order": purchase_order_pdf.filename},
                      "extracted": {"invoice": clean(invoice), "purchase_order": clean(po)}}
        return run_analysis(req, "PDF_DOCUMENTS_ANALYZED", {"filenames": extraction["filenames"], "file_sha256": {"invoice": invoice["file_sha256"], "purchase_order": po["file_sha256"]}}, extraction)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/documents/analyze-three-way")
async def analyze_three_way_documents(
    invoice_pdf: UploadFile = File(...),
    purchase_order_pdf: UploadFile = File(...),
    goods_receipt_pdf: UploadFile = File(...),
    vendor_record_pdf: UploadFile | None = File(None),
    case_name: str = Form("Three-way matched procurement case"),
    tolerance_percent: float = Form(0.0),
):
    """Extract invoice, PO and goods receipt PDFs and run three-way verification."""
    uploads = [(invoice_pdf, "invoice", "UPLOAD-INV"), (purchase_order_pdf, "purchase_order", "UPLOAD-PO"), (goods_receipt_pdf, "goods_receipt", "UPLOAD-GR")]
    if vendor_record_pdf is not None:
        uploads.append((vendor_record_pdf, "vendor_record", "UPLOAD-VM"))
    extracted, methods = {}, {}
    try:
        for upload, kind, source_id in uploads:
            if upload.content_type not in ("application/pdf", "application/octet-stream"):
                raise HTTPException(415, f"{kind.replace('_', ' ').title()} must be a PDF")
            extracted[kind], methods[kind] = _extract(await upload.read(), kind, source_id)
        invoice, po, gr = extracted["invoice"], extracted["purchase_order"], extracted["goods_receipt"]
        for kind, record in (("invoice", invoice), ("purchase order", po), ("goods receipt", gr)):
            if not record.get("vendor"):
                raise ValueError(f"Could not extract vendor/supplier from the {kind}. Include a labelled Vendor: or Supplier: field.")
        if invoice.get("amount") is None or po.get("amount") is None:
            raise ValueError("Could not extract invoice and purchase-order total amounts.")
        if po.get("quantity") is None:
            raise ValueError("Could not extract ordered quantity from the purchase order. Add a labelled 'Quantity:' field.")
        if gr.get("received_quantity") is None:
            raise ValueError("Could not extract received quantity from the goods receipt. Add a labelled 'Received quantity:' field.")
        req = AnalyzeRequest(case_name=case_name, invoice=invoice, purchase_order=po, goods_receipt=gr, vendor_record=extracted.get("vendor_record"), tolerance_percent=tolerance_percent)
        clean = lambda r: {k: v for k, v in r.items() if k != "raw_text"}
        filenames = {kind: upload.filename for upload, kind, _ in uploads}
        extraction = {"method": "PDF text extraction with optional OCR and optional source-grounded LLM enrichment", "ocr_enabled": ocr_available(),
                      "llm_enabled": bool(os.getenv("VERITAS_LLM_API_KEY")), "workflow": "three-way-match", "extraction_methods": methods,
                      "filenames": filenames, "extracted": {k: clean(v) for k, v in extracted.items()}}
        return run_analysis(req, "THREE_WAY_DOCUMENTS_ANALYZED",
                            {"filenames": filenames, "file_sha256": {k: v["file_sha256"] for k, v in extracted.items()}}, extraction)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/decisions")
def list_decisions():
    return sorted(decisions.values(), key=lambda x: x["created_at"], reverse=True)


@app.get("/api/decisions/{decision_id}")
def get_decision(decision_id: str):
    if decision_id not in decisions:
        raise HTTPException(404, "Decision not found")
    return decisions[decision_id]


@app.get("/api/decisions/{decision_id}/trace")
def get_trace(decision_id: str):
    """Full machine-readable audit trail: evidence -> reasoning -> uncertainty -> conflicts -> policy -> decision -> outcome."""
    if decision_id not in decisions:
        raise HTTPException(404, "Decision not found")
    return build_trace(decisions[decision_id])


@app.get("/api/decisions/{decision_id}/graph")
def get_graph(decision_id: str):
    if decision_id not in decisions:
        raise HTTPException(404, "Decision not found")
    return build_graph(decisions[decision_id])


@app.post("/api/decisions/{decision_id}/feedback")
def add_feedback(decision_id: str, req: FeedbackRequest):
    try:
        record = apply_feedback(decision_id, req)
    except FeedbackError as exc:
        raise HTTPException(exc.status, exc.message)
    feedback.append({"decision_id": decision_id, "actual_outcome": req.actual_outcome, "notes": req.notes, "created_at": record.get("recorded_at")})
    return record


@app.get("/api/audit/verify")
def verify_audit():
    return audit_log.verify()


@app.get("/api/audit/events")
def audit_events():
    return list(reversed(audit_log.events))


@app.post("/api/demo/tamper")
def tamper_demo():
    """Non-destructive: tampers with a *copy* of the chain and shows that verification catches it."""
    result = audit_log.simulate_tamper()
    return {"tampered_copy_verification": result, "real_chain": audit_log.verify(),
            "note": "The stored audit log was not modified; only an in-memory copy was altered for this demonstration."}


@app.get("/api/learning/report")
def learning_report():
    return calibration_report(decisions.values())


@app.post("/api/demo/simulate-history")
def simulate(n: int = 60, seed: int = 7):
    if not DEMO_MODE:
        raise HTTPException(403, "Demo mode disabled")
    return simulate_history(max(1, min(n, 300)), seed)


@app.post("/api/demo/reset")
def reset_demo():
    """Clear decisions, outcomes, calibration and the audit chain (demo databases only)."""
    if not DEMO_MODE:
        raise HTTPException(403, "Demo mode disabled")
    with connect() as con:
        for table in ("decisions", "feedback", "audit_events"):
            con.execute(f"DELETE FROM {table}")
    learner.reset()
    return {"reset": True}


@app.get("/api/metrics")
def metrics():
    items = list(decisions.values())
    total = len(items)
    counts = {k: sum(1 for d in items if d["decision"] == k) for k in ["APPROVE", "REJECT", "ESCALATE", "REQUEST_EVIDENCE"]}
    report = calibration_report(items)
    labelled = [d for d in items if (d.get("outcome") or {}).get("actual_outcome") in ("CORRECT", "INCORRECT")]
    return {
        "total_decisions": total,
        "decision_counts": counts,
        "conflicts_detected": sum(len(d["conflicts"]) for d in items),
        "average_evidence_sufficiency": round(sum(d["evidence_sufficiency"] for d in items) / total, 2) if total else 0,
        "average_confidence": round(sum(d["confidence"]["value"] for d in items) / total, 3) if total else 0,
        "gated_decisions": sum(1 for d in items if d.get("gated")),
        "feedback_records": len(feedback),
        "labelled_feedback": len(labelled),
        "accuracy": report["accuracy"], "brier_score": report["brier_score"],
        "expected_calibration_error": report["expected_calibration_error"],
        "gate_threshold": GATE_THRESHOLD,
        "audit_integrity": audit_log.verify(),
        "note": "Metrics describe this running instance; they are not a benchmark of general model performance.",
    }
