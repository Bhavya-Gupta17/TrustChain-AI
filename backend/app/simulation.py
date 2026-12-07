"""Synthetic labelled history for demonstrating the learning loop.

Cases run through the *real* engine and feedback pipeline; only the ground
truth ("what a human reviewer later decided") comes from a hidden world model.
Everything is flagged synthetic and uses made-up vendors.
"""
import random

from .schemas import AnalyzeRequest, DocumentRecord, FeedbackRequest, FieldCorrection
from .pipeline import run_analysis, apply_feedback, FeedbackError
from .store import decisions
from .learning import calibration_report

VENDORS = ["ACME Industries", "Northstar Supplies", "Bharat Components Pvt Ltd", "Zenith Traders", "Kaveri Packaging"]
KINDS = [("clean", .28), ("small_drift", .20), ("mid_drift", .06), ("big_drift", .10), ("missing_gr", .07),
         ("short_receipt", .06), ("vendor_typo", .06), ("ocr_misread", .09), ("duplicate", .05), ("clean_ocr", .03)]


def _docs(i, vendor, qty, amount):
    mk = lambda sid, t, **kw: DocumentRecord(source_id=f"{sid}-S{i}", source_type=t, source_locator=f"synthetic/{sid}-S{i}.pdf", **kw)
    return dict(
        invoice=mk("INV", "invoice", vendor=vendor, document_number=f"INV-S{i}", amount=amount, currency="INR", quantity=qty, purchase_order=f"PO-S{i}", date="2026-12-01"),
        purchase_order=mk("PO", "purchase_order", vendor=vendor, document_number=f"PO-S{i}", amount=round(amount, 2), currency="INR", quantity=qty, date="2026-11-20"),
        goods_receipt=mk("GR", "goods_receipt", vendor=vendor, document_number=f"GR-S{i}", quantity=qty, received_quantity=qty, purchase_order=f"PO-S{i}", date="2026-11-29"),
        vendor_record=mk("VM", "vendor_record", vendor=vendor, document_number=f"V-{i % 5}"),
    )


def _maybe(rng, p, truth_if_true, alt):
    return truth_if_true if rng.random() < p else alt


def generate(rng, i, kind, approved_pool):
    vendor, qty = rng.choice(VENDORS), rng.choice([10, 20, 50, 100])
    po_amount = float(rng.choice([12500, 22000, 42500, 80000]))
    d = _docs(i, vendor, qty, po_amount)
    corrections, event = [], ""
    if kind == "clean":
        truth = _maybe(rng, .93, "APPROVE", "ESCALATE"); event = "" if truth == "APPROVE" else "irregularity found in later audit"
    elif kind == "small_drift":
        d["invoice"].amount = round(po_amount * (1 + rng.uniform(.002, .018)), 2)
        truth = _maybe(rng, .85, "APPROVE", "ESCALATE"); event = "rounding/freight difference accepted" if truth == "APPROVE" else "difference was a real overcharge"
    elif kind == "mid_drift":
        d["invoice"].amount = round(po_amount * (1 + rng.uniform(.03, .08)), 2)
        truth = _maybe(rng, .70, "ESCALATE", "APPROVE")
    elif kind == "big_drift":
        d["invoice"].amount = round(po_amount * (1 + rng.uniform(.10, .25)), 2)
        truth = _maybe(rng, .95, "ESCALATE", "APPROVE")
    elif kind == "missing_gr":
        d["goods_receipt"] = None; truth = "REQUEST_EVIDENCE"
    elif kind == "short_receipt":
        d["goods_receipt"].received_quantity = qty * rng.choice([.5, .8, .9])
        d["invoice"].quantity = qty
        truth = _maybe(rng, .9, "ESCALATE", "APPROVE")
    elif kind == "vendor_typo":
        d["invoice"].vendor = vendor.replace("Industries", "Industires").replace("Supplies", "Suplies").replace("Traders", "Tradres").replace("Packaging", "Packagng").replace("Components", "Componets")
        truth = _maybe(rng, .90, "APPROVE", "ESCALATE")
    elif kind in ("ocr_misread", "clean_ocr"):
        conf = {"vendor": .80, "amount": .60 if kind == "ocr_misread" else .75, "quantity": .80, "purchase_order": .80}
        for key in ("invoice", "purchase_order", "goods_receipt"):
            if d[key]:
                d[key].field_confidence, d[key].extraction_method = dict(conf), "ocr"
        if kind == "ocr_misread":
            d["invoice"].amount = round(po_amount * rng.choice([1.1, .1, 1.28]), 2)  # OCR misread
            truth = "APPROVE"; corrections = [FieldCorrection(source_type="invoice", field="amount", true_value=po_amount)]
            event = "invoice amount was mis-read from scan"
        else:
            truth = _maybe(rng, .92, "APPROVE", "ESCALATE")
    elif kind == "duplicate" and approved_pool:
        prior = rng.choice(approved_pool)["inputs"]["invoice"]
        d["invoice"].document_number, d["invoice"].vendor, d["invoice"].amount = prior["document_number"], prior["vendor"], prior["amount"]
        d["purchase_order"].vendor = d["goods_receipt"].vendor = d["vendor_record"].vendor = prior["vendor"]
        d["purchase_order"].amount, d["purchase_order"].quantity = prior["amount"], prior.get("quantity")
        d["invoice"].quantity = prior.get("quantity"); d["goods_receipt"].quantity = d["goods_receipt"].received_quantity = prior.get("quantity")
        truth, event = "REJECT", "duplicate payment avoided"
    else:
        truth = _maybe(rng, .93, "APPROVE", "ESCALATE")
    payload = {k: v for k, v in d.items() if v is not None}
    return AnalyzeRequest(case_name=f"[SIM] {kind.replace('_', ' ')} #{i}", **payload), truth, corrections, event


def simulate_history(n=60, seed=7):
    rng = random.Random(seed)
    names, weights = zip(*KINDS)
    start = len(decisions)
    shown, gated, errors = [], 0, 0
    for i in range(start + 1, start + n + 1):
        kind = rng.choices(names, weights)[0]
        approved_pool = [x for x in decisions.values() if x.get("synthetic") and x["decision"] == "APPROVE"]
        req, truth, corrections, event = generate(rng, i, kind, approved_pool)
        d = run_analysis(req, event_type="SIMULATED_DECISION_CREATED", synthetic=True)
        gated += 1 if d["gated"] else 0
        try:
            fb = apply_feedback(d["decision_id"], FeedbackRequest(
                actual_outcome="CORRECT" if truth == d["decision"] else "INCORRECT",
                actual_decision=None if truth == d["decision"] else truth,
                outcome_event=event, corrected_fields=corrections if truth != d["decision"] else [], notes="synthetic ground truth"))
        except FeedbackError:
            continue
        errors += 0 if fb["match"] else 1
        shown.append({"kind": kind, "decision": d["decision"], "truth": truth, "confidence": d["confidence"]["value"], "match": fb["match"],
                      "attribution": (fb.get("attribution") or {}).get("category")})
    report = calibration_report(decisions.values())
    return {"cases": len(shown), "errors": errors, "gated_approvals": gated, "seed": seed,
            "accuracy": report["accuracy"], "brier_first_half": report["brier_first_half"], "brier_second_half": report["brier_second_half"],
            "expected_calibration_error": report["expected_calibration_error"], "error_attribution": report["error_attribution"],
            "policy_suggestions": report["policy_suggestions"],
            "note": "Synthetic cases with a hidden world model; results demonstrate the learning mechanism, not real-world accuracy."}
