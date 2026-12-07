"""Shared analysis + outcome-feedback pipeline (used by the API and the simulator)."""
from datetime import datetime, timezone

from .engine import analyze_case
from .learning import learner, attribute_error
from .schemas import AnalyzeRequest, FeedbackRequest
from .store import decisions, audit_log


class FeedbackError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def run_analysis(req: AnalyzeRequest, event_type="DECISION_CREATED", extra=None, extraction=None, synthetic=False):
    result = analyze_case(req, history=decisions.values() if req.check_duplicates else None, learner=learner)
    if synthetic:
        result["synthetic"] = True
    if extraction:
        result["document_extraction"] = extraction
    event = audit_log.append(event_type, {
        "decision_id": result["decision_id"], "decision": result["decision"], "proposed_decision": result["proposed_decision"],
        "case_name": result["case_name"], "evidence_ids": [e["evidence_id"] for e in result["evidence"]],
        "conflict_count": len(result["conflicts"]), "confidence": result["confidence"]["value"],
        "confidence_signature": result["confidence"]["signature"], "trace_hash": result["trace_hash"], **(extra or {}),
    })
    result["audit_hash"] = event["hash"]
    decisions[result["decision_id"]] = result
    return result


def apply_feedback(decision_id: str, req: FeedbackRequest):
    if decision_id not in decisions:
        raise FeedbackError(404, "Decision not found")
    d = decisions[decision_id]
    existing = d.get("outcome")
    if existing and existing.get("actual_outcome") != "PENDING":
        raise FeedbackError(409, "An outcome has already been recorded for this decision; learning is applied once per decision.")
    now = datetime.now(timezone.utc).isoformat()
    predicted = d["decision"]

    if req.actual_outcome == "PENDING":
        d["outcome"] = {"actual_outcome": "PENDING", "predicted": predicted, "actual": None, "match": None, "recorded_at": now, "notes": req.notes}
        decisions[decision_id] = d
        event = audit_log.append("OUTCOME_PENDING", {"decision_id": decision_id, "notes": req.notes})
        return {**d["outcome"], "audit_hash": event["hash"]}

    correct = req.actual_outcome == "CORRECT"
    actual = predicted if correct else req.actual_decision
    if correct and req.actual_decision and req.actual_decision != predicted:
        raise FeedbackError(422, "actual_outcome is CORRECT but actual_decision differs from the predicted decision.")
    if not correct and req.actual_decision == predicted:
        raise FeedbackError(422, "actual_outcome is INCORRECT but actual_decision equals the predicted decision.")

    before = d["confidence"]["value"]
    corrections = [c.model_dump() for c in req.corrected_fields]
    attribution = None if correct else attribute_error(d, actual, corrections, analyze_case, AnalyzeRequest)

    learner.record_outcome(d, correct)
    if d.get("gated") and actual is not None:
        # Shadow-evaluate the approval the gate blocked: would approving have been right?
        shadow = d["confidence"].get("gated_from", {})
        if shadow.get("signature"):
            learner.bump_pattern(shadow["signature"], "APPROVE", actual == "APPROVE")
    bad_keys = set(attribution["components"]) if attribution and attribution["category"] == "EXTRACTION_ERROR" else set()
    if correct or bad_keys:
        learner.record_field_outcomes(d, bad_keys)

    after = learner.confidence(d["confidence"]["prior"], d["confidence"]["signature"])["value"]
    y = 1 if correct else 0
    d["outcome"] = {
        "actual_outcome": req.actual_outcome, "predicted": predicted, "actual": actual, "match": correct, "recorded_at": now,
        "event": req.outcome_event, "notes": req.notes, "corrected_fields": corrections,
        "brier_term": round((before - y) ** 2, 4),
        "confidence_update": {"signature": d["confidence"]["signature"], "before": before, "after": after, "delta": round(after - before, 4)},
        "attribution": attribution,
    }
    decisions[decision_id] = d
    event = audit_log.append("OUTCOME_RECORDED", {
        "decision_id": decision_id, "trace_hash": d["trace_hash"], "predicted": predicted, "actual": actual, "match": correct,
        "event": req.outcome_event, "attribution": attribution["category"] if attribution else None,
        "attribution_verified": attribution["verified"] if attribution else None,
        "confidence_update": d["outcome"]["confidence_update"], "notes": req.notes,
    })
    return {**d["outcome"], "decision_id": decision_id, "audit_hash": event["hash"]}
