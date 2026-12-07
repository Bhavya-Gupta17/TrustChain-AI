"""Deterministic decision engine with a built-in audit trail.

The engine never lets a model override policy.  Every decision carries:
evidence -> reasoning path -> uncertainty -> conflicts -> policy constraints
-> confidence -> decision, all machine-readable and cross-referenced by IDs.
"""
import difflib
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from uuid import uuid4

from .schemas import AnalyzeRequest, EvidenceItem, PolicyCheck
from . import learning

ENGINE_VERSION = "2.0.0"
FIELDS = ["vendor", "document_number", "amount", "currency", "quantity", "purchase_order", "received_quantity"]
LEGAL_SUFFIXES = {"ltd", "limited", "pvt", "private", "inc", "llp", "co", "corp", "corporation", "company", "llc", "plc"}
FUZZY_MATCH_THRESHOLD = 0.92

POLICIES = [
    {"id": "POL-H1", "text": "An exact duplicate of an already-approved invoice is rejected."},
    {"id": "POL-H2", "text": "Any HIGH-severity conflict is escalated to a human and never auto-resolved."},
    {"id": "POL-H3", "text": "Missing mandatory evidence (purchase order, goods receipt) means REQUEST_EVIDENCE; never approve or reject on absent evidence."},
    {"id": "POL-H4", "text": "Lower-severity inconsistencies are escalated for review."},
    {"id": "POL-H5", "text": "Missing supporting evidence (e.g. vendor master) requests that evidence before approval."},
    {"id": "POL-G1", "text": f"Auto-approval requires calibrated confidence >= {learning.GATE_THRESHOLD:.2f}; otherwise escalate."},
    {"id": "POL-A1", "text": "Language models may only propose fields grounded in source text; rules alone decide."},
]


def vendor_key(value):
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().casefold().replace("&", " and ")
    tokens = [t for t in re.sub(r"[^a-z0-9 ]", " ", text).split() if t not in LEGAL_SUFFIXES]
    return " ".join(tokens)


def vendor_similarity(a, b):
    ka, kb = vendor_key(a), vendor_key(b)
    return 1.0 if ka == kb else round(difflib.SequenceMatcher(None, ka, kb).ratio(), 3)


def _norm(value):
    return " ".join(str(value or "").casefold().replace("&", "and").split())


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def trace_hash(core):
    return hashlib.sha256(_canonical(core).encode()).hexdigest()


def _parse_date(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return None


def analyze_case(req: AnalyzeRequest, history=None, learner=None):
    """history: previously stored decisions (for duplicate detection). learner: calibration store."""
    invoice, po, gr, vendor = req.invoice, req.purchase_order, req.goods_receipt, req.vendor_record

    # ---------------------------------------------------------------- evidence
    evidence, ev_index = [], {}
    for source in (invoice, po, gr, vendor):
        if not source:
            continue
        for field in FIELDS:
            value = getattr(source, field, None)
            if value is None:
                continue
            base_conf = (source.field_confidence or {}).get(field)
            if base_conf is not None and learner is not None:
                base_conf = learner.effective_field_confidence(f"{source.source_type}.{field}", base_conf)
            ev = EvidenceItem(
                evidence_id=f"EV-{len(evidence) + 1:03d}", source_id=source.source_id, source_type=source.source_type,
                field=field, value=value, source_locator=source.source_locator,
                extraction_confidence=round(base_conf, 3) if base_conf is not None else None,
                snippet=(source.field_snippets or {}).get(field), file_sha256=source.file_sha256)
            evidence.append(ev)
            ev_index[(source.source_type, field)] = ev.evidence_id

    def ev(source, *fields):
        return [ev_index[(source.source_type, f)] for f in fields if source and (source.source_type, f) in ev_index]

    conflicts, checks, missing, uncertainty = [], [], [], []

    def add_check(rule, desc, passed, detail, evidence_ids, policy_ref):
        checks.append(PolicyCheck(rule_id=rule, description=desc, result="PASSED" if passed else "FAILED",
                                  details=detail, evidence_ids=evidence_ids, policy_ref=policy_ref))

    def add_conflict(ctype, severity, field, srcs, values, message, evidence_ids, rule):
        conflicts.append({"id": f"CF-{len(conflicts) + 1}", "type": ctype, "severity": severity, "field": field,
                          "sources": srcs, "values": values, "message": message,
                          "evidence_ids": evidence_ids, "rule_id": rule})

    def add_uncertainty(kind, severity, description, evidence_ids=None):
        uncertainty.append({"id": f"UN-{len(uncertainty) + 1}", "kind": kind, "severity": severity,
                            "description": description, "evidence_ids": evidence_ids or []})

    amount_delta_pct = None
    exact_duplicate = None

    # ------------------------------------------------- duplicate invoice check
    if req.check_duplicates and history and invoice.document_number:
        for prior in history:
            pi = (prior.get("inputs") or {}).get("invoice") or {}
            if _norm(pi.get("document_number")) == _norm(invoice.document_number) and vendor_key(pi.get("vendor")) == vendor_key(invoice.vendor):
                if prior.get("decision") == "APPROVE":
                    same_amount = pi.get("amount") == invoice.amount
                    add_check("DUPLICATE_INVOICE", "Invoice must not duplicate an already-approved invoice", False,
                              f"Invoice {invoice.document_number} from this vendor was approved in {prior['decision_id']} (amount {pi.get('amount')} vs {invoice.amount})",
                              ev(invoice, "document_number", "vendor", "amount"), "POL-H1")
                    add_conflict("DUPLICATE_INVOICE", "HIGH", "document_number", [invoice.source_id, prior["decision_id"]],
                                 [invoice.document_number, invoice.document_number],
                                 "Invoice number was already approved for this vendor." if same_amount else "Invoice number was already approved with a different amount.",
                                 ev(invoice, "document_number", "vendor", "amount"), "DUPLICATE_INVOICE")
                    if same_amount:
                        exact_duplicate = prior["decision_id"]
                    break
                add_uncertainty("PRIOR_ANALYSIS", "LOW", f"This invoice number was previously analysed as {prior['decision']} ({prior['decision_id']}); not yet approved, so not treated as a duplicate.",
                                ev(invoice, "document_number"))
                break
        else:
            add_check("DUPLICATE_INVOICE", "Invoice must not duplicate an already-approved invoice", True,
                      "No approved invoice with the same vendor and number in history", ev(invoice, "document_number", "vendor"), "POL-H1")

    # ------------------------------------------------------------ purchase order
    if po is None:
        missing.append("Purchase order")
        add_check("PO_PRESENT", "Purchase order is mandatory", False, "No purchase order supplied", [], "POL-H3")
    else:
        add_check("PO_PRESENT", "Purchase order is mandatory", True, f"Found {po.document_number or po.source_id}", ev(po, "document_number"), "POL-H3")

        if invoice.amount is not None and po.amount is not None:
            allowed = max(abs(po.amount) * req.tolerance_percent / 100, 0.01)
            delta = invoice.amount - po.amount
            amount_delta_pct = (delta / po.amount * 100) if po.amount else None
            passed = abs(delta) <= allowed
            ids = ev(invoice, "amount") + ev(po, "amount")
            add_check("AMOUNT_MATCH", "Invoice amount must match PO within configured tolerance", passed,
                      f"Invoice={invoice.amount:.2f}; PO={po.amount:.2f}; delta={delta:.2f} ({amount_delta_pct:+.2f}%); tolerance={allowed:.2f}" if amount_delta_pct is not None else f"Invoice={invoice.amount:.2f}; PO={po.amount:.2f}",
                      ids, "POL-H2")
            if not passed:
                add_conflict("AMOUNT_MISMATCH", "HIGH", "amount", [invoice.source_id, po.source_id], [invoice.amount, po.amount],
                             "Invoice amount differs from purchase order.", ids, "AMOUNT_MATCH")
        else:
            missing.append("Comparable invoice and PO amounts")

        if invoice.currency and po.currency:
            passed = invoice.currency.upper() == po.currency.upper()
            ids = ev(invoice, "currency") + ev(po, "currency")
            add_check("CURRENCY_MATCH", "Invoice and PO currencies must match", passed, f"Invoice={invoice.currency}; PO={po.currency}", ids, "POL-H2")
            if not passed:
                add_conflict("CURRENCY_MISMATCH", "HIGH", "currency", [invoice.source_id, po.source_id], [invoice.currency, po.currency], "Currency mismatch.", ids, "CURRENCY_MATCH")

        if invoice.vendor and po.vendor:
            sim = vendor_similarity(invoice.vendor, po.vendor)
            passed = sim >= FUZZY_MATCH_THRESHOLD
            ids = ev(invoice, "vendor") + ev(po, "vendor")
            add_check("VENDOR_MATCH", "Invoice vendor must match PO vendor", passed,
                      f"Invoice={invoice.vendor}; PO={po.vendor}; name similarity={sim:.2f}", ids, "POL-H2")
            if not passed:
                add_conflict("VENDOR_MISMATCH", "HIGH", "vendor", [invoice.source_id, po.source_id], [invoice.vendor, po.vendor],
                             "Vendor names differ; verify legal entity identity.", ids, "VENDOR_MATCH")
            elif sim < 1.0:
                add_uncertainty("FUZZY_VENDOR_MATCH", "MEDIUM", f"Vendor names matched by normalisation/similarity ({sim:.2f}), not exact equality: '{invoice.vendor}' vs '{po.vendor}'.", ids)
        else:
            missing.append("Vendor identity on invoice and PO")

        if invoice.purchase_order and po.document_number:
            passed = _norm(invoice.purchase_order) == _norm(po.document_number)
            ids = ev(invoice, "purchase_order") + ev(po, "document_number")
            add_check("PO_REFERENCE_MATCH", "Invoice PO reference must match supplied PO", passed,
                      f"Invoice reference={invoice.purchase_order}; PO={po.document_number}", ids, "POL-H2")
            if not passed:
                add_conflict("PO_REFERENCE_MISMATCH", "HIGH", "purchase_order", [invoice.source_id, po.source_id], [invoice.purchase_order, po.document_number],
                             "Invoice references a different purchase order.", ids, "PO_REFERENCE_MATCH")

        d_inv, d_po = _parse_date(invoice.date), _parse_date(po.date)
        if d_inv and d_po and d_inv < d_po:
            add_uncertainty("DATE_SEQUENCE", "MEDIUM", f"Invoice date {invoice.date} is earlier than PO date {po.date}.")

    # ------------------------------------------------------------ goods receipt
    if gr is None:
        missing.append("Goods receipt")
        add_check("GR_PRESENT", "Goods receipt is required", False, "No goods receipt supplied", [], "POL-H3")
    else:
        add_check("GR_PRESENT", "Goods receipt is required", True, f"Found {gr.document_number or gr.source_id}", ev(gr, "document_number"), "POL-H3")
        expected = po.quantity if po else invoice.quantity
        received = gr.received_quantity if gr.received_quantity is not None else gr.quantity
        if expected is not None and received is not None:
            passed = received >= expected
            exp_ids = ev(po, "quantity") if po else ev(invoice, "quantity")
            ids = exp_ids + ev(gr, "received_quantity", "quantity")[:1]
            add_check("QUANTITY_RECEIVED", "Received quantity must cover ordered quantity", passed, f"Expected={expected}; received={received}", ids, "POL-H4")
            if not passed:
                add_conflict("QUANTITY_SHORTFALL", "MEDIUM", "quantity", [(po.source_id if po else invoice.source_id), gr.source_id], [expected, received],
                             "Received quantity is below ordered quantity.", ids, "QUANTITY_RECEIVED")
        else:
            missing.append("Comparable ordered and received quantities")
        if invoice.quantity is not None and received is not None:
            passed = invoice.quantity <= received
            ids = ev(invoice, "quantity") + ev(gr, "received_quantity", "quantity")[:1]
            add_check("QUANTITY_BILLED", "Invoice must not bill more than was received", passed, f"Billed={invoice.quantity}; received={received}", ids, "POL-H2")
            if not passed:
                add_conflict("OVERBILLED_QUANTITY", "HIGH", "quantity", [invoice.source_id, gr.source_id], [invoice.quantity, received],
                             "Invoice bills more units than were received.", ids, "QUANTITY_BILLED")

    # ------------------------------------------------------------- vendor master
    if vendor is None:
        if req.require_vendor_master:
            missing.append("Vendor master record")
            add_check("VENDOR_RECORD_PRESENT", "Vendor master record should be present", False, "No vendor master record supplied", [], "POL-H5")
    else:
        add_check("VENDOR_RECORD_PRESENT", "Vendor master record should be present", True, f"Found {vendor.document_number or vendor.source_id}", ev(vendor, "document_number", "vendor"), "POL-H5")
        if invoice.vendor and vendor.vendor and vendor_similarity(invoice.vendor, vendor.vendor) < FUZZY_MATCH_THRESHOLD:
            ids = ev(invoice, "vendor") + ev(vendor, "vendor")
            add_check("VENDOR_MASTER_MATCH", "Invoice vendor must match vendor master", False, f"Invoice={invoice.vendor}; master={vendor.vendor}", ids, "POL-H2")
            add_conflict("VENDOR_MASTER_MISMATCH", "HIGH", "vendor", [invoice.source_id, vendor.source_id], [invoice.vendor, vendor.vendor],
                         "Invoice vendor differs from vendor master record.", ids, "VENDOR_MASTER_MATCH")

    # ----------------------------------------------------- extraction uncertainty
    for e in evidence:
        if e.extraction_confidence is not None and e.extraction_confidence < 0.85 and e.field in ("amount", "vendor", "quantity", "received_quantity", "purchase_order"):
            add_uncertainty("LOW_EXTRACTION_CONFIDENCE", "MEDIUM" if e.extraction_confidence >= 0.6 else "HIGH",
                            f"{e.source_type}.{e.field} was extracted with confidence {e.extraction_confidence:.2f} ({'snippet: ' + e.snippet if e.snippet else 'no snippet'}).", [e.evidence_id])

    # ---------------------------------------------------------- decision hierarchy
    high = any(c["severity"] == "HIGH" for c in conflicts)
    decisive = None
    if exact_duplicate:
        proposed, decisive = "REJECT", "POL-H1"
        rationale = f"This invoice duplicates one already approved ({exact_duplicate}); paying it again would be a duplicate payment."
    elif high:
        proposed, decisive = "ESCALATE", "POL-H2"
        rationale = "Material evidence conflicts require human review before a financial decision."
    elif po is None or gr is None:
        proposed, decisive = "REQUEST_EVIDENCE", "POL-H3"
        rationale = "Mandatory supporting evidence is missing; no approval or rejection is justified."
    elif conflicts:
        proposed, decisive = "ESCALATE", "POL-H4"
        rationale = "One or more evidence inconsistencies require human review."
    elif missing:
        proposed, decisive = "REQUEST_EVIDENCE", "POL-H5"
        rationale = "Additional evidence is required to complete the review."
    else:
        proposed, decisive = "APPROVE", None
        rationale = "Required records are present and the configured deterministic checks passed."

    # ---------------------------------------------------------------- confidence
    total_required = 5 if req.require_vendor_master else 4
    present = sum([po is not None, gr is not None, (vendor is not None) if req.require_vendor_master else True,
                   invoice.amount is not None and po is not None and po.amount is not None,
                   invoice.vendor is not None and po is not None and po.vendor is not None])
    sufficiency = round(present / total_required, 2)
    used = {i for c in checks for i in c.evidence_ids}
    confs = [e.extraction_confidence for e in evidence if e.evidence_id in used and e.extraction_confidence is not None]
    extraction_reliability = round(min(confs), 3) if confs else 1.0
    fuzzy = [vendor_similarity(invoice.vendor, po.vendor)] if po and invoice.vendor and po.vendor else []
    match_certainty = round(min(fuzzy), 3) if fuzzy else 1.0
    quality = round(sufficiency * extraction_reliability * match_certainty, 4)
    prior = learning.prior_from_quality(quality)

    def conf_for(decision):
        failed = [c.rule_id for c in checks if c.result == "FAILED"]
        sig = learning.make_signature(decision, failed, amount_delta_pct)
        return learning.beta_confidence(prior, *(learner.pattern(sig) if learner else (0, 0)), sig)

    confidence = conf_for(proposed)
    decision, gated = proposed, False
    if proposed == "APPROVE" and confidence["value"] < learning.GATE_THRESHOLD:
        decision, gated = "ESCALATE", True
        rationale = (f"Rules would approve, but calibrated confidence {confidence['value']:.2f} is below the {learning.GATE_THRESHOLD:.2f} "
                     "auto-approval gate (learned from past outcomes), so a human must review.")
        decisive = "POL-G1"
        prior_conf = confidence
        checks.append(PolicyCheck(rule_id="CONFIDENCE_GATE", description="Auto-approval requires calibrated confidence above the gate", result="FAILED",
                                  details=f"confidence={prior_conf['value']:.2f} < gate={learning.GATE_THRESHOLD:.2f} for pattern {prior_conf['signature']}", evidence_ids=[], policy_ref="POL-G1"))
        c, i = learner.pattern("ESCALATE|CONFIDENCE_GATE") if learner else (0, 0)
        confidence = learning.beta_confidence(prior, c, i, "ESCALATE|CONFIDENCE_GATE")
        confidence["gated_from"] = prior_conf
    elif proposed == "APPROVE":
        checks.append(PolicyCheck(rule_id="CONFIDENCE_GATE", description="Auto-approval requires calibrated confidence above the gate", result="PASSED",
                                  details=f"confidence={confidence['value']:.2f} >= gate={learning.GATE_THRESHOLD:.2f}", evidence_ids=[], policy_ref="POL-G1"))
    confidence["factors"] = {"evidence_sufficiency": sufficiency, "extraction_reliability": extraction_reliability,
                             "match_certainty": match_certainty, "evidence_quality": quality}

    # annotate evidence rows implicated in conflicts / verified by passing checks
    conflict_ev = {i for c in conflicts for i in c["evidence_ids"]}
    passed_ev = {i for c in checks if c.result == "PASSED" for i in c.evidence_ids}
    evidence = [e.model_copy(update={"status": "CONFLICTED" if e.evidence_id in conflict_ev else "VERIFIED" if e.evidence_id in passed_ev else "INFORMATIONAL"}) for e in evidence]
    ev_by_id = {e.evidence_id: e for e in evidence}

    # ------------------------------------------------------------- reasoning path
    path = [{"step": 1, "type": "EVIDENCE_COLLECTION", "statement": f"Collected {len(evidence)} evidence items from {len({e.source_id for e in evidence})} source document(s).", "evidence_ids": [], "rule_ids": []}]
    for c in checks:
        if c.rule_id == "CONFIDENCE_GATE":
            continue
        vals = ", ".join(f"{ev_by_id[i].evidence_id}={ev_by_id[i].source_type}.{ev_by_id[i].field}" for i in c.evidence_ids if i in ev_by_id)
        path.append({"step": len(path) + 1, "type": "POLICY_CHECK", "statement": f"{c.description}: {c.details} → {c.result}" + (f" [uses {vals}]" if vals else ""),
                     "evidence_ids": c.evidence_ids, "rule_ids": [c.rule_id]})
    for u in uncertainty:
        path.append({"step": len(path) + 1, "type": "UNCERTAINTY_NOTE", "statement": u["description"], "evidence_ids": u["evidence_ids"], "rule_ids": []})
    path.append({"step": len(path) + 1, "type": "HIERARCHY", "statement": f"Applied decision hierarchy ({decisive or 'no blocking rule'}): proposed {proposed}. {rationale if not gated else ''}".strip(),
                 "evidence_ids": sorted({i for c in conflicts for i in c["evidence_ids"]}), "rule_ids": [decisive] if decisive else []})
    path.append({"step": len(path) + 1, "type": "CONFIDENCE",
                 "statement": f"Evidence quality {quality:.2f} (sufficiency {sufficiency:.2f} × extraction {extraction_reliability:.2f} × match {match_certainty:.2f}) gives prior {prior:.2f}; "
                              f"pattern {confidence['signature']} has {confidence['observations']['n']} labelled outcome(s) → calibrated confidence {confidence['value']:.2f} "
                              f"[{confidence['low']:.2f}, {confidence['high']:.2f}], status {confidence['status']}.",
                 "evidence_ids": [], "rule_ids": ["POL-G1"] if proposed == "APPROVE" else []})
    if gated:
        path.append({"step": len(path) + 1, "type": "GATE", "statement": rationale, "evidence_ids": [], "rule_ids": ["POL-G1"]})
    path.append({"step": len(path) + 1, "type": "DECISION", "statement": f"Final decision: {decision}.", "evidence_ids": [], "rule_ids": [decisive] if decisive else []})

    policy_constraints = [{**p, "triggered": p["id"] == decisive, "decisive": p["id"] == decisive} for p in POLICIES]

    inputs = req.model_dump(exclude_none=True)
    for key in ("invoice", "purchase_order", "goods_receipt", "vendor_record"):
        if inputs.get(key):
            inputs[key].pop("raw_text", None)

    core = {
        "engine_version": ENGINE_VERSION,
        "decision": decision, "proposed_decision": proposed, "gated": gated,
        "evidence": [e.model_dump() for e in evidence],
        "conflicts": conflicts, "missing_evidence": sorted(set(missing)),
        "uncertainty": uncertainty, "policy_checks": [c.model_dump() for c in checks],
        "reasoning_path": path, "confidence": confidence,
    }
    return {
        "decision_id": f"DEC-{uuid4().hex[:8].upper()}",
        "case_name": req.case_name,
        "decision": decision,
        "proposed_decision": proposed,
        "gated": gated,
        "rationale": rationale,
        "evidence_sufficiency": sufficiency,
        "confidence": confidence,
        "evidence": core["evidence"],
        "conflicts": conflicts,
        "missing_evidence": core["missing_evidence"],
        "uncertainty": uncertainty,
        "policy_checks": core["policy_checks"],
        "policy_constraints": policy_constraints,
        "reasoning_path": path,
        "inputs": inputs,
        "engine_version": ENGINE_VERSION,
        "trace_hash": trace_hash(core),
        "outcome": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
