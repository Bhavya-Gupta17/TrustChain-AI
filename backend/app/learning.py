"""Confidence calibration, outcome learning and error attribution.

Design (deliberately simple and inspectable):

* Every decision gets a *pattern signature* (final decision + failed rules,
  with the amount delta bucketed).  Confidence is the posterior mean of a
  Beta distribution over "this decision will be judged correct downstream".
* The prior comes from evidence quality (coverage x extraction reliability x
  match certainty).  Each labelled outcome adds one pseudo-observation to the
  pattern, so confidence moves toward observed accuracy as evidence accrues.
* Auto-approval is gated on that confidence (policy POL-G1): once learned
  confidence for an approval pattern falls below the gate, the engine stops
  auto-approving it and escalates instead.  This closes the loop.
* When a decision turns out wrong, `attribute_error` replays the case with
  counterfactual changes (corrected field, relaxed tolerance, ...) to find
  the pipeline stage most plausibly responsible.  Replay-verified
  attributions are marked `verified: true`; heuristic ones are not.
"""
import math
from datetime import datetime, timezone

from .store import connect

GATE_THRESHOLD = 0.75        # minimum calibrated confidence for auto-approval
PRIOR_STRENGTH = 4.0         # pseudo-observations carried by the evidence prior
FIELD_PRIOR_STRENGTH = 10.0  # pseudo-observations behind an extraction confidence
TOLERANCE_SWEEP = [0.5, 1.0, 2.0, 5.0]

with connect() as _con:
    _con.execute("CREATE TABLE IF NOT EXISTS calibration_patterns (signature TEXT PRIMARY KEY, decision TEXT NOT NULL, correct INTEGER NOT NULL DEFAULT 0, incorrect INTEGER NOT NULL DEFAULT 0)")
    _con.execute("CREATE TABLE IF NOT EXISTS rule_stats (rule_id TEXT PRIMARY KEY, fired INTEGER NOT NULL DEFAULT 0, confirmed INTEGER NOT NULL DEFAULT 0, overridden INTEGER NOT NULL DEFAULT 0)")
    _con.execute("CREATE TABLE IF NOT EXISTS field_reliability (key TEXT PRIMARY KEY, ok INTEGER NOT NULL DEFAULT 0, bad INTEGER NOT NULL DEFAULT 0)")
    _con.execute("CREATE TABLE IF NOT EXISTS calibration_log (id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT NOT NULL, ts TEXT NOT NULL, signature TEXT NOT NULL, predicted REAL NOT NULL, outcome INTEGER NOT NULL, brier REAL NOT NULL)")


# ---------------------------------------------------------------- signatures
def amount_bucket(delta_pct):
    if delta_pct is None:
        return ""
    d = abs(delta_pct)
    return "<=2%" if d <= 2 else "2-10%" if d <= 10 else ">10%"


def make_signature(decision, failed_rules, amount_delta_pct=None):
    parts = []
    for rule in sorted(set(failed_rules)):
        parts.append(f"{rule}:{amount_bucket(amount_delta_pct)}" if rule == "AMOUNT_MATCH" and amount_delta_pct is not None else rule)
    return f"{decision}|{'+'.join(parts)}"


# ------------------------------------------------------------------ learner
class Learner:
    """Thin read/write layer over the calibration tables."""

    # -- reads
    def pattern(self, signature):
        with connect() as con:
            row = con.execute("SELECT correct, incorrect FROM calibration_patterns WHERE signature=?", (signature,)).fetchone()
        return (row[0], row[1]) if row else (0, 0)

    def field_stats(self, key):
        with connect() as con:
            row = con.execute("SELECT ok, bad FROM field_reliability WHERE key=?", (key,)).fetchone()
        return (row[0], row[1]) if row else (0, 0)

    def effective_field_confidence(self, key, base):
        ok, bad = self.field_stats(key)
        return (base * FIELD_PRIOR_STRENGTH + ok) / (FIELD_PRIOR_STRENGTH + ok + bad)

    def confidence(self, prior_p, signature):
        c, i = self.pattern(signature)
        return beta_confidence(prior_p, c, i, signature)

    # -- writes
    def bump_pattern(self, signature, decision, correct):
        """Shadow evaluation: credit/debit a pattern without logging a prediction."""
        with connect() as con:
            con.execute("INSERT INTO calibration_patterns(signature, decision, correct, incorrect) VALUES(?,?,0,0) ON CONFLICT(signature) DO NOTHING", (signature, decision))
            col = "correct" if correct else "incorrect"
            con.execute(f"UPDATE calibration_patterns SET {col} = {col} + 1 WHERE signature=?", (signature,))

    def record_outcome(self, decision_record, correct, delta_pct=None):
        sig = decision_record["confidence"]["signature"]
        predicted = decision_record["confidence"]["value"]
        with connect() as con:
            con.execute("INSERT INTO calibration_patterns(signature, decision, correct, incorrect) VALUES(?,?,0,0) ON CONFLICT(signature) DO NOTHING", (sig, decision_record["decision"]))
            con.execute(f"UPDATE calibration_patterns SET {'correct' if correct else 'incorrect'} = {'correct' if correct else 'incorrect'} + 1 WHERE signature=?", (sig,))
            for check in decision_record["policy_checks"]:
                if check["result"] == "FAILED":
                    con.execute("INSERT INTO rule_stats(rule_id) VALUES(?) ON CONFLICT(rule_id) DO NOTHING", (check["rule_id"],))
                    con.execute(f"UPDATE rule_stats SET fired = fired + 1, {'confirmed' if correct else 'overridden'} = {'confirmed' if correct else 'overridden'} + 1 WHERE rule_id=?", (check["rule_id"],))
            y = 1 if correct else 0
            con.execute("INSERT INTO calibration_log(decision_id, ts, signature, predicted, outcome, brier) VALUES(?,?,?,?,?,?)",
                        (decision_record["decision_id"], datetime.now(timezone.utc).isoformat(), sig, predicted, y, round((predicted - y) ** 2, 6)))

    def record_field_outcomes(self, decision_record, bad_keys):
        """Extraction reliability: +ok for PDF-extracted fields on a confirmed-correct decision,
        +bad for fields an attribution verified as mis-extracted."""
        with connect() as con:
            for e in decision_record["evidence"]:
                if e.get("extraction_confidence") is None:
                    continue
                key = f"{e['source_type']}.{e['field']}"
                con.execute("INSERT INTO field_reliability(key) VALUES(?) ON CONFLICT(key) DO NOTHING", (key,))
                if key in bad_keys:
                    con.execute("UPDATE field_reliability SET bad = bad + 1 WHERE key=?", (key,))
                elif not bad_keys:
                    con.execute("UPDATE field_reliability SET ok = ok + 1 WHERE key=?", (key,))
            for key in bad_keys:  # make sure a bad key is recorded even without matching evidence
                con.execute("INSERT INTO field_reliability(key, bad) VALUES(?,0) ON CONFLICT(key) DO NOTHING", (key,))

    def reset(self):
        with connect() as con:
            for table in ("calibration_patterns", "rule_stats", "field_reliability", "calibration_log"):
                con.execute(f"DELETE FROM {table}")


learner = Learner()


# ---------------------------------------------------------------- confidence
def beta_confidence(prior_p, correct, incorrect, signature=""):
    a0, b0 = prior_p * PRIOR_STRENGTH, (1 - prior_p) * PRIOR_STRENGTH
    a, b = a0 + correct, b0 + incorrect
    mean = a / (a + b)
    sd = math.sqrt(a * b / ((a + b) ** 2 * (a + b + 1)))
    n = correct + incorrect
    return {
        "value": round(mean, 4),
        "low": round(max(0.0, mean - 1.96 * sd), 4),
        "high": round(min(1.0, mean + 1.96 * sd), 4),
        "prior": round(prior_p, 4),
        "observations": {"correct": correct, "incorrect": incorrect, "n": n},
        "status": "prior_only" if n == 0 else "learning" if n < 5 else "calibrated",
        "signature": signature,
        "method": "Beta posterior; prior from evidence quality, updated by labelled outcomes (approx. 95% credible interval)",
    }


def prior_from_quality(quality):
    return round(0.55 + 0.40 * max(0.0, min(1.0, quality)), 4)


# --------------------------------------------------------------- attribution
def _apply_corrections(inputs, corrections):
    import copy
    new = copy.deepcopy(inputs)
    applied = []
    for c in corrections:
        doc = new.get(c["source_type"])
        if doc is None:
            continue
        doc[c["field"]] = c["true_value"]
        applied.append(f"{c['source_type']}.{c['field']} → {c['true_value']}")
    return new, applied


def _replay(analyze_case, AnalyzeRequest, inputs, **overrides):
    payload = dict(inputs)
    payload.update(overrides)
    payload["check_duplicates"] = False
    result = analyze_case(AnalyzeRequest.model_validate(payload), history=None, learner=None)
    return result["decision"]


def attribute_error(decision, actual, corrections, analyze_case, AnalyzeRequest):
    """Return an attribution dict for a wrong decision, or None when it was right."""
    pred = decision["decision"]
    if actual is None:
        return {"category": "UNDETERMINED", "stage": "unknown", "verified": False, "components": [],
                "explanation": "The outcome was marked incorrect but no correct decision was supplied, so the responsible stage cannot be isolated.",
                "counterfactuals": [], "recommended_action": "Record what the decision should have been to enable counterfactual replay."}
    if pred == actual:
        return None
    inputs = decision.get("inputs") or {}
    cfs = []
    failed = [c["rule_id"] for c in decision["policy_checks"] if c["result"] == "FAILED"]
    conflict_types = sorted({c["type"] for c in decision["conflicts"]})
    base = {"verified": False, "components": [], "counterfactuals": cfs}

    # 1. Extraction: replaying with the human-corrected field values.
    if corrections:
        new_inputs, applied = _apply_corrections(inputs, corrections)
        flipped = _replay(analyze_case, AnalyzeRequest, new_inputs)
        cfs.append({"change": "Apply corrected values: " + "; ".join(applied), "new_decision": flipped, "matches_actual": flipped == actual})
        low = [f"{c['source_type']}.{c['field']}" for c in corrections]
        conf_note = ", ".join(f"{e['source_type']}.{e['field']} extraction confidence {e['extraction_confidence']:.2f}" for e in decision["evidence"] if e.get("extraction_confidence") is not None and f"{e['source_type']}.{e['field']}" in low)
        if flipped != pred:
            return {**base, "category": "EXTRACTION_ERROR", "stage": "extraction", "verified": flipped == actual,
                    "components": low,
                    "explanation": f"Replaying with the corrected value(s) changes the decision from {pred} to {flipped}"
                                   + (f" (the correct outcome). {conf_note}." if flipped == actual else ". The field was wrong, though other issues may remain."),
                    "recommended_action": "Lower trust in these fields, require human confirmation when extraction confidence is low, or improve OCR/extraction for this layout."}

    # 2. Confidence gate blocked an approval that was actually fine.
    if decision.get("gated") and actual == "APPROVE":
        return {**base, "category": "CONFIDENCE_GATE_OVERCAUTIOUS", "stage": "policy_gate", "components": ["POL-G1"],
                "explanation": f"The rules approved this case but the learned confidence ({decision['confidence']['value']:.2f}) was below the {GATE_THRESHOLD:.2f} gate, so it was escalated unnecessarily.",
                "recommended_action": "Review whether the approval pattern's recent failures were real; the gate relaxes automatically as correct outcomes accumulate."}

    # 3. Over-cautious: escalated / requested evidence, but approval was right.
    if pred in ("ESCALATE", "REQUEST_EVIDENCE") and actual == "APPROVE":
        only_amount = set(conflict_types) <= {"AMOUNT_MISMATCH"} and "AMOUNT_MISMATCH" in conflict_types
        if only_amount:
            for t in TOLERANCE_SWEEP:
                new = _replay(analyze_case, AnalyzeRequest, inputs, tolerance_percent=t)
                cfs.append({"change": f"Amount tolerance {t}%", "new_decision": new, "matches_actual": new == actual})
                if new == actual:
                    return {**base, "category": "RULE_THRESHOLD_TOO_STRICT", "stage": "rule_threshold", "verified": True, "components": ["AMOUNT_MATCH"],
                            "recommended_tolerance_percent": t,
                            "explanation": f"The amount difference was within {t}% and a human judged approval correct. Replay confirms a {t}% tolerance would have approved it.",
                            "recommended_action": f"Consider a {t}% amount tolerance for this vendor class (human sign-off required before changing policy)."}
        only_vendor_master = not conflict_types and decision["missing_evidence"] == ["Vendor master record"]
        if only_vendor_master:
            new = _replay(analyze_case, AnalyzeRequest, inputs, require_vendor_master=False)
            cfs.append({"change": "Vendor master not mandatory", "new_decision": new, "matches_actual": new == actual})
            return {**base, "category": "EVIDENCE_REQUIREMENT_TOO_STRICT", "stage": "evidence_requirement", "verified": new == actual, "components": ["VENDOR_RECORD_PRESENT"],
                    "explanation": "The only gap was the vendor master record and a human judged approval correct.",
                    "recommended_action": "Make the vendor master optional for vendors already verified in the master list."}
        return {**base, "category": "CONFLICT_FALSE_POSITIVE", "stage": "conflict_detection", "components": conflict_types or failed,
                "explanation": f"Detected conflict(s) {', '.join(conflict_types) or ', '.join(failed) or 'none'} did not warrant blocking approval.",
                "recommended_action": "Inspect the detector (e.g. vendor-name normalisation) for these conflict types."}

    # 4. False approve: approved but should not have been.
    if pred == "APPROVE" and actual != "APPROVE":
        weak = [u for u in decision.get("uncertainty", []) if u.get("severity") in ("MEDIUM", "HIGH")]
        if weak:
            return {**base, "category": "UNDETECTED_UNCERTAINTY", "stage": "uncertainty_handling", "components": [u["kind"] for u in weak],
                    "explanation": "Uncertainty signals were present (" + "; ".join(u["description"] for u in weak[:3]) + ") but they were not strong enough to block approval.",
                    "recommended_action": "Raise the confidence gate or treat these signals as blocking."}
        return {**base, "category": "POLICY_COVERAGE_GAP", "stage": "policy_rules", "components": ["rule_set"],
                "explanation": "All existing rules and evidence passed, so no stage flagged the problem. The failure mode is not covered by current policy.",
                "recommended_action": "Add a rule or data source that detects this failure mode; the confidence for approvals has been lowered to reflect it."}

    # 5. Remaining combinations are severity-ordering disagreements.
    return {**base, "category": "DECISION_HIERARCHY_MISMATCH", "stage": "decision_hierarchy", "components": failed or conflict_types,
            "explanation": f"Evidence was assessed as {pred} but the correct handling was {actual}; the severity ordering in the decision hierarchy may need adjusting.",
            "recommended_action": "Review the decision hierarchy for this conflict combination."}


# ------------------------------------------------------------------ reports
def calibration_report(decisions):
    with connect() as con:
        patterns = con.execute("SELECT signature, decision, correct, incorrect FROM calibration_patterns ORDER BY (correct+incorrect) DESC").fetchall()
        rules = con.execute("SELECT rule_id, fired, confirmed, overridden FROM rule_stats ORDER BY fired DESC").fetchall()
        fields = con.execute("SELECT key, ok, bad FROM field_reliability ORDER BY (ok+bad) DESC").fetchall()
        log = con.execute("SELECT predicted, outcome, brier FROM calibration_log ORDER BY id").fetchall()

    n = len(log)
    bins = []
    for lo, hi in [(0, .5), (.5, .7), (.7, .85), (.85, .95), (.95, 1.01)]:
        rows = [r for r in log if lo <= r[0] < hi]
        if rows:
            bins.append({"range": f"{lo:.2f}-{min(hi, 1):.2f}", "n": len(rows), "mean_confidence": round(sum(r[0] for r in rows) / len(rows), 3), "observed_accuracy": round(sum(r[1] for r in rows) / len(rows), 3)})
    ece = round(sum(b["n"] * abs(b["mean_confidence"] - b["observed_accuracy"]) for b in bins) / n, 4) if n else None
    running, series = 0.0, []
    for idx, r in enumerate(log, 1):
        running += r[2]
        series.append({"n": idx, "running_brier": round(running / idx, 4), "confidence": r[0], "outcome": r[1]})

    attributions = {}
    suggestions = {}
    for d in decisions:
        attr = (d.get("outcome") or {}).get("attribution")
        if attr:
            attributions[attr["category"]] = attributions.get(attr["category"], 0) + 1
            if attr["category"] == "RULE_THRESHOLD_TOO_STRICT":
                s = suggestions.setdefault("tolerance", {"cases": 0, "max_tolerance_needed": 0})
                s["cases"] += 1
                s["max_tolerance_needed"] = max(s["max_tolerance_needed"], attr.get("recommended_tolerance_percent", 0))
    policy_suggestions = []
    if "tolerance" in suggestions:
        s = suggestions["tolerance"]
        policy_suggestions.append(f"{s['cases']} escalation(s) on small amount differences were judged unnecessary; a {s['max_tolerance_needed']}% amount tolerance would have auto-resolved them (requires human policy approval).")
    if attributions.get("EXTRACTION_ERROR"):
        policy_suggestions.append(f"{attributions['EXTRACTION_ERROR']} extraction error(s) found; require human confirmation of low-confidence extracted fields.")
    if attributions.get("POLICY_COVERAGE_GAP"):
        policy_suggestions.append(f"{attributions['POLICY_COVERAGE_GAP']} wrongly approved case(s) were invisible to every rule; add a detection rule or data source.")

    return {
        "gate_threshold": GATE_THRESHOLD,
        "labelled_outcomes": n,
        "accuracy": round(sum(r[1] for r in log) / n, 4) if n else None,
        "brier_score": round(sum(r[2] for r in log) / n, 4) if n else None,
        "expected_calibration_error": ece,
        "brier_first_half": round(sum(r[2] for r in log[: n // 2]) / (n // 2), 4) if n >= 4 else None,
        "brier_second_half": round(sum(r[2] for r in log[n // 2:]) / (n - n // 2), 4) if n >= 4 else None,
        "calibration_bins": bins,
        "brier_series": series,
        "patterns": [{"signature": s, "decision": d, "correct": c, "incorrect": i, "n": c + i,
                      "observed_accuracy": round(c / (c + i), 3) if c + i else None,
                      "confidence_at_prior_0.90": beta_confidence(0.90, c, i, s)["value"]} for s, d, c, i in patterns],
        "rules": [{"rule_id": r, "fired": f, "confirmed": c, "overridden": o, "precision": round(c / f, 3) if f else None} for r, f, c, o in rules],
        "fields": [{"key": k, "ok": ok, "bad": bad, "learned_reliability": round((0.95 * FIELD_PRIOR_STRENGTH + ok) / (FIELD_PRIOR_STRENGTH + ok + bad), 3)} for k, ok, bad in fields],
        "error_attribution": attributions,
        "policy_suggestions": policy_suggestions,
    }
