"""Tests for the self-auditing features: trace, graph, confidence, learning, attribution."""
from fastapi.testclient import TestClient
from app.main import app
from app.engine import vendor_similarity

client = TestClient(app)
run = lambda sid: client.post(f"/api/analyze/scenario/{sid}").json()


def fb(did, **body):
    return client.post(f"/api/decisions/{did}/feedback", json=body)


# ------------------------------------------------------------ trace / graph
def test_trace_has_full_audit_chain_and_verifies():
    d = run("mismatch")
    t = client.get(f"/api/decisions/{d['decision_id']}/trace").json()
    for key in ("schema", "sources", "evidence", "reasoning_path", "uncertainty", "conflicts", "policy", "confidence", "decision", "outcome", "integrity"):
        assert key in t
    assert t["integrity"]["recomputed_matches"] is True
    assert t["decision"]["final"] == "ESCALATE" and t["outcome"] is None
    ids = {e["evidence_id"] for e in t["evidence"]}
    assert all(i in ids for c in t["conflicts"] for i in c["evidence_ids"])       # conflicts link to real evidence
    assert all(i in ids for s in t["reasoning_path"] for i in s["evidence_ids"])  # so does the reasoning path


def test_graph_edges_reference_existing_nodes_and_connect_to_decision():
    d = run("mismatch")
    g = client.get(f"/api/decisions/{d['decision_id']}/graph").json()
    nodes = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in nodes and e["target"] in nodes for e in g["edges"])
    kinds = {e["kind"] for e in g["edges"]}
    assert {"provides", "input_to", "raises", "drives"} <= kinds


# --------------------------------------------------------------- engine v2
def test_missing_info_reported_and_confidence_present():
    d = run("missing_po")
    assert d["decision"] == "REQUEST_EVIDENCE" and "Purchase order" in d["missing_evidence"]
    c = d["confidence"]
    assert 0 <= c["low"] <= c["value"] <= c["high"] <= 1 and c["status"] == "prior_only"


def test_duplicate_invoice_rejected_only_after_approval():
    first = run("matched")
    assert first["decision"] == "APPROVE"
    dup = run("duplicate")
    assert dup["decision"] == "REJECT"
    assert any(c["type"] == "DUPLICATE_INVOICE" for c in dup["conflicts"])


def test_repeated_demo_scenario_is_not_a_duplicate():
    run("matched"); assert run("matched")["decision"] == "APPROVE"


def test_vendor_normalisation_handles_suffix_and_accents_but_not_different_entities():
    assert vendor_similarity("ACME Industries Pvt Ltd", "Acme Industries") == 1.0
    assert vendor_similarity("Acmé Industries", "ACME Industries") == 1.0
    assert vendor_similarity("ACME Industries", "Acmé Industrial Ltd") < 0.92


# --------------------------------------------------------------- learning
def test_wrong_outcomes_lower_confidence_and_close_the_loop_via_gate():
    first = run("matched")
    assert first["decision"] == "APPROVE" and first["confidence"]["value"] >= 0.9
    r = fb(first["decision_id"], actual_outcome="INCORRECT", actual_decision="ESCALATE", outcome_event="irregularity found").json()
    assert r["confidence_update"]["after"] < r["confidence_update"]["before"]
    assert r["attribution"]["category"] == "POLICY_COVERAGE_GAP"
    second = run("matched")
    fb(second["decision_id"], actual_outcome="INCORRECT", actual_decision="ESCALATE")
    third = run("matched")
    assert third["proposed_decision"] == "APPROVE"
    assert third["decision"] == "ESCALATE" and third["gated"] is True      # engine stopped auto-approving
    assert any(c["rule_id"] == "CONFIDENCE_GATE" and c["result"] == "FAILED" for c in third["policy_checks"])


def test_gate_relaxes_when_shadow_evaluation_shows_approval_was_right():
    for _ in range(2):
        d = run("matched"); fb(d["decision_id"], actual_outcome="INCORRECT", actual_decision="ESCALATE")
    for _ in range(8):
        g = run("matched")
        if not g["gated"]:
            return
        r = fb(g["decision_id"], actual_outcome="INCORRECT", actual_decision="APPROVE").json()  # human says approve was right
        assert r["attribution"]["category"] == "CONFIDENCE_GATE_OVERCAUTIOUS"
    raise AssertionError("gate never relaxed")


def test_feedback_applied_once_and_validated():
    d = run("matched")
    assert fb(d["decision_id"], actual_outcome="INCORRECT").status_code == 200       # no actual decision -> undetermined
    assert fb(d["decision_id"], actual_outcome="CORRECT").status_code == 409
    e = run("mismatch")
    assert fb(e["decision_id"], actual_outcome="CORRECT", actual_decision="APPROVE").status_code == 422
    assert fb(e["decision_id"], actual_outcome="INCORRECT", actual_decision="ESCALATE").status_code == 422


# ------------------------------------------------------- error attribution
def test_extraction_error_is_attributed_by_counterfactual_replay():
    d = run("ocr_low_conf")
    assert d["decision"] == "ESCALATE" and any(u["kind"] == "LOW_EXTRACTION_CONFIDENCE" for u in d["uncertainty"])
    r = fb(d["decision_id"], actual_outcome="INCORRECT", actual_decision="APPROVE",
           corrected_fields=[{"source_type": "invoice", "field": "amount", "true_value": 80000}]).json()
    a = r["attribution"]
    assert a["category"] == "EXTRACTION_ERROR" and a["verified"] is True and "invoice.amount" in a["components"]
    assert a["counterfactuals"][0]["new_decision"] == "APPROVE"
    rep = client.get("/api/learning/report").json()
    assert any(f["key"] == "invoice.amount" and f["bad"] == 1 for f in rep["fields"])


def test_threshold_error_recommends_tolerance_verified_by_replay():
    d = run("small_drift")
    assert d["decision"] == "ESCALATE"
    a = fb(d["decision_id"], actual_outcome="INCORRECT", actual_decision="APPROVE").json()["attribution"]
    assert a["category"] == "RULE_THRESHOLD_TOO_STRICT" and a["verified"] and a["recommended_tolerance_percent"] == 2.0


def test_trace_includes_outcome_and_attribution_after_feedback():
    d = run("small_drift")
    fb(d["decision_id"], actual_outcome="INCORRECT", actual_decision="APPROVE")
    t = client.get(f"/api/decisions/{d['decision_id']}/trace").json()
    assert t["outcome"]["match"] is False and t["error_attribution"]["category"] == "RULE_THRESHOLD_TOO_STRICT"
    assert t["integrity"]["recomputed_matches"] is True       # outcome never rewrites the decision-time core
    assert client.get("/api/audit/verify").json()["valid"] is True


# --------------------------------------------------------------- simulation
def test_simulation_runs_learns_and_reports_calibration():
    r = client.post("/api/demo/simulate-history?n=80&seed=7").json()
    assert r["cases"] >= 70
    rep = client.get("/api/learning/report").json()
    assert rep["labelled_outcomes"] >= 70 and rep["patterns"] and rep["calibration_bins"]
    assert r["brier_second_half"] <= r["brier_first_half"]        # confidence improves with experience
    assert client.get("/api/audit/verify").json()["valid"] is True
