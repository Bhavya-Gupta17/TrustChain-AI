"""Machine-readable decision trace and evidence graph.

The trace is the full audit trail in one JSON document:
evidence -> reasoning path -> uncertainty -> conflicts -> policy constraints
-> confidence -> decision -> post-decision outcome -> error attribution.
"""
from .engine import trace_hash

TRACE_SCHEMA = "trustchain.decision-trace/1.0"


def _core(d):
    return {
        "engine_version": d["engine_version"], "decision": d["decision"], "proposed_decision": d["proposed_decision"],
        "gated": d["gated"], "evidence": d["evidence"], "conflicts": d["conflicts"], "missing_evidence": d["missing_evidence"],
        "uncertainty": d["uncertainty"], "policy_checks": d["policy_checks"], "reasoning_path": d["reasoning_path"],
        "confidence": d["confidence"],
    }


def verify_trace(d):
    """Recompute the hash of the decision-time core and compare to the stored one."""
    return trace_hash(_core(d)) == d.get("trace_hash")


def build_trace(d, audit_events=None):
    documents = {}
    for e in d["evidence"]:
        doc = documents.setdefault(e["source_id"], {"source_id": e["source_id"], "source_type": e["source_type"], "locator": e["source_locator"],
                                                    "file_sha256": e.get("file_sha256"), "evidence_ids": []})
        doc["evidence_ids"].append(e["evidence_id"])
    outcome = d.get("outcome")
    return {
        "schema": TRACE_SCHEMA,
        "decision_id": d["decision_id"],
        "case_name": d["case_name"],
        "created_at": d["created_at"],
        "engine_version": d["engine_version"],
        "integrity": {"trace_hash": d["trace_hash"], "recomputed_matches": verify_trace(d), "audit_hash": d.get("audit_hash")},
        "sources": list(documents.values()),
        "evidence": d["evidence"],
        "reasoning_path": d["reasoning_path"],
        "uncertainty": {
            "items": d["uncertainty"],
            "missing_information": d["missing_evidence"],
            "evidence_sufficiency": d["evidence_sufficiency"],
        },
        "conflicts": d["conflicts"],
        "policy": {"constraints": d["policy_constraints"], "checks": d["policy_checks"]},
        "confidence": d["confidence"],
        "decision": {"proposed": d["proposed_decision"], "final": d["decision"], "gated_by_confidence": d["gated"], "rationale": d["rationale"]},
        "outcome": ({
            "predicted": outcome["predicted"], "actual": outcome["actual"], "match": outcome["match"],
            "recorded_at": outcome["recorded_at"], "event": outcome.get("event"), "notes": outcome.get("notes"),
            "brier_term": outcome.get("brier_term"), "confidence_update": outcome.get("confidence_update"),
        } if outcome and outcome.get("actual_outcome") != "PENDING" else ({"status": "PENDING"} if outcome else None)),
        "error_attribution": (outcome or {}).get("attribution"),
    }


def build_graph(d):
    """Nodes + edges with a `layer` for layout: 0 documents, 1 evidence, 2 checks, 3 findings, 4 decision, 5 outcome."""
    nodes, edges = [], []
    seen_docs = {}
    for e in d["evidence"]:
        if e["source_id"] not in seen_docs:
            seen_docs[e["source_id"]] = f"doc:{e['source_id']}"
            nodes.append({"id": seen_docs[e["source_id"]], "type": "document", "layer": 0, "label": e["source_type"].replace("_", " "),
                          "sub": e["source_id"], "sha256": e.get("file_sha256")})
        nodes.append({"id": e["evidence_id"], "type": "evidence", "layer": 1, "label": e["field"].replace("_", " "), "sub": e["evidence_id"],
                      "value": str(e["value"]), "status": e["status"], "confidence": e.get("extraction_confidence")})
        edges.append({"source": seen_docs[e["source_id"]], "target": e["evidence_id"], "kind": "provides"})
    for c in d["policy_checks"]:
        nid = f"check:{c['rule_id']}"
        nodes.append({"id": nid, "type": "check", "layer": 2, "label": c["rule_id"].replace("_", " ").lower(), "sub": c.get("policy_ref") or "", "status": c["result"], "detail": c["details"]})
        for eid in c.get("evidence_ids", []):
            edges.append({"source": eid, "target": nid, "kind": "input_to"})
    conflict_check = {c["rule_id"]: f"check:{c['rule_id']}" for c in d["conflicts"]}
    for c in d["conflicts"]:
        nid = f"conflict:{c['id']}"
        nodes.append({"id": nid, "type": "conflict", "layer": 3, "label": c["type"].replace("_", " ").lower(), "sub": c["severity"], "detail": c["message"]})
        if c["rule_id"] in conflict_check:
            edges.append({"source": conflict_check[c["rule_id"]], "target": nid, "kind": "raises"})
        edges.append({"source": nid, "target": "decision", "kind": "drives"})
    for u in d["uncertainty"]:
        nid = f"unc:{u['id']}"
        nodes.append({"id": nid, "type": "uncertainty", "layer": 3, "label": u["kind"].replace("_", " ").lower(), "sub": u["severity"], "detail": u["description"]})
        for eid in u["evidence_ids"]:
            edges.append({"source": eid, "target": nid, "kind": "weakens"})
        edges.append({"source": nid, "target": "decision", "kind": "lowers_confidence"})
    for i, m in enumerate(d["missing_evidence"]):
        nid = f"missing:{i}"
        nodes.append({"id": nid, "type": "missing", "layer": 3, "label": m, "sub": "MISSING"})
        edges.append({"source": nid, "target": "decision", "kind": "blocks"})
    for c in d["policy_checks"]:
        if c["result"] == "PASSED":
            edges.append({"source": f"check:{c['rule_id']}", "target": "decision", "kind": "supports"})
        elif c["rule_id"] == "CONFIDENCE_GATE":
            edges.append({"source": f"check:{c['rule_id']}", "target": "decision", "kind": "gates"})
    nodes.append({"id": "decision", "type": "decision", "layer": 4, "label": d["decision"].replace("_", " "), "sub": f"confidence {d['confidence']['value']:.2f}"})
    outcome = d.get("outcome")
    if outcome and outcome.get("actual_outcome") != "PENDING":
        nodes.append({"id": "outcome", "type": "outcome", "layer": 5, "label": f"actual: {outcome['actual']}", "sub": "MATCH" if outcome["match"] else "MISMATCH"})
        edges.append({"source": "decision", "target": "outcome", "kind": "compared_with"})
        attr = outcome.get("attribution")
        if attr:
            nodes.append({"id": "attribution", "type": "attribution", "layer": 5, "label": attr["category"].replace("_", " ").lower(), "sub": attr["stage"], "detail": attr["explanation"]})
            edges.append({"source": "outcome", "target": "attribution", "kind": "attributed_to"})
    node_ids = {n["id"] for n in nodes}
    edges = [e for e in edges if e["source"] in node_ids and e["target"] in node_ids]
    return {"nodes": nodes, "edges": edges}
