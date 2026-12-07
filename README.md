# TrustChain AI (VERITAS) — a self-auditing AI decision engine

> **Problem (SNH-AI-05):** an AI decision like `APPROVE` is useless unless you can see *why*, *how sure* it is, *what it ignored*, and *whether it turned out right*.
>
> **TrustChain's answer:** every decision ships with its own audit trail
> `evidence → reasoning path → uncertainty → conflicts → policy → decision → outcome`,
> and every recorded outcome changes how confident the system is next time.

Domain: procurement three-way match (invoice ↔ purchase order ↔ goods receipt ↔ vendor master). Synthetic data only.

## What each requirement maps to

| Requirement | Where it lives |
|---|---|
| Identify evidence used | Evidence register; every item has an ID. Checks, conflicts and reasoning steps reference evidence IDs (`engine.py`) |
| Track source provenance | Document → field → text snippet → extraction confidence; SHA-256 of each uploaded PDF (`document_extraction.py`) |
| Detect conflicting evidence | Amount, currency, vendor (fuzzy), PO reference, billed-vs-received qty, duplicate invoice, vendor master; severity-ranked |
| Estimate confidence | Calibrated Beta posterior with 95% interval; prior from evidence quality; status `prior_only → learning → calibrated` (`learning.py`) |
| Identify missing information | Missing mandatory/optional documents and uncomparable fields, plus low-confidence extractions listed as uncertainty |
| Machine-readable decision trace | `GET /api/decisions/{id}/trace` → schema `trustchain.decision-trace/1.0` (example: `docs/sample_decision_trace.json`), hash-verified |
| Compare predicted vs actual | Outcome form → predicted, actual, match, Brier term, confidence before → after |
| Update future confidence | Pattern posteriors + per-field extraction trust. **Closed loop:** below 75% learned confidence, auto-approval is blocked (`POL-G1`) |
| Evidence graph | `GET /api/decisions/{id}/graph`: documents → evidence → checks → findings → decision → outcome, with hover-trace UI |
| Error attribution | Counterfactual replay finds the responsible stage: extraction, rule threshold, evidence requirement, confidence gate, policy coverage gap, hierarchy |

## How confidence works (and why it is honest)

1. **Prior** = `0.55 + 0.40 × evidence_quality`, where quality = evidence sufficiency × worst extraction confidence × vendor-match certainty.
2. **Pattern** = final decision + failed rules (amount delta bucketed: ≤2%, 2–10%, >10%).
3. **Posterior** = Beta(prior·4 + correct, (1−prior)·4 + incorrect). Its mean is the confidence; ±1.96 sd is the interval.
4. Each labelled outcome adds one observation. With none, the UI says **PRIOR ONLY**; it never pretends to be calibrated.
5. **Shadow evaluation:** when the gate blocks an approval, the later outcome still credits or debits the *approval* pattern, so the gate can relax as well as tighten.
6. Quality is measured, not claimed: Brier score, expected calibration error and a reliability chart on the Learning page.

## Error attribution by counterfactual replay

When a decision is wrong, the engine re-runs the stored case with one change at a time:

* human-corrected field value → flips to the right answer? → **EXTRACTION_ERROR (verified)**
* amount tolerance 0.5 / 1 / 2 / 5% → first one that flips → **RULE_THRESHOLD_TOO_STRICT**, with a recommended tolerance
* vendor master made optional → **EVIDENCE_REQUIREMENT_TOO_STRICT**
* gate blocked a good approval → **CONFIDENCE_GATE_OVERCAUTIOUS**
* approved with weak signals → **UNDETECTED_UNCERTAINTY**; approved with no signals at all → **POLICY_COVERAGE_GAP**

Attributions are labelled `VERIFIED BY REPLAY` or `HEURISTIC`. Aggregated, they become *policy suggestions* (never auto-applied).

## Run it

```bash
# backend
cd backend && python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend && npm install && npm run dev        # http://localhost:5173
```

Or `docker compose up --build`. Tests: `cd backend && python -m pytest -q` (23 tests, isolated temporary database).

## 3-minute demo (also shown on the Overview page)

1. **Amount mismatch** → ESCALATE. Reasoning path, then Evidence graph: hover the conflict to trace it back to the source documents.
2. **Scanned invoice, amount mis-read** → mark wrong (should be APPROVE), tick *field extracted wrongly*, true value `80000` → **extraction error, verified by replay**; confidence 79% → 63%.
3. **Matched invoice** twice, each marked wrong → third run is **blocked by the confidence gate**: the system stopped trusting itself.
4. **Learning → Simulate 60 historical cases** → Brier score falls; AMOUNT_MATCH shows ~50% precision; a 2% tolerance is suggested.
5. **Audit chain → tamper demo** (non-destructive: tampers a copy and shows detection).

## API

`POST /api/analyze` · `POST /api/analyze/scenario/{id}` · `POST /api/documents/analyze-three-way` (PDF) · `GET /api/decisions` · `GET /api/decisions/{id}/trace` · `GET /api/decisions/{id}/graph` · `POST /api/decisions/{id}/feedback` · `GET /api/learning/report` · `GET /api/metrics` · `GET /api/audit/verify` · `GET /api/audit/events` · `POST /api/demo/simulate-history` · `POST /api/demo/tamper` · `POST /api/demo/reset` (demo mode only; `VERITAS_DEMO_MODE=0` disables).

## Design principles

* **Rules decide, models assist.** An optional LLM may only propose fields whose text appears verbatim in the source; it never changes a decision (`POL-A1`).
* **Evidence-first.** No conclusion without referenced evidence; absence of evidence yields `REQUEST_EVIDENCE`, never approve/reject.
* **Fail toward humans.** Low confidence, conflicts and ambiguity all route to `ESCALATE`.
* **Tamper-evident.** Decisions, outcomes and learning updates are SHA-256 hash-chained; each trace carries a recomputable hash.

## Honest limitations

* Synthetic data. The simulator's ground truth is a hidden world model: it demonstrates the *mechanism*, not real-world accuracy.
* Calibration needs real labelled outcomes; with few, confidence is mostly the prior (and says so).
* Pattern-level learning does not model vendor- or amount-specific risk.
* Hash chaining is tamper-*evident*, not tamper-*proof*; anchor the head hash externally in production.
* No authentication, encryption at rest, malware scanning or multi-user support. SQLite is single-instance. OCR needs Tesseract and was not exercised in the automated tests. Docker files were not run in the build environment.

## Layout

```
backend/app/  engine.py (rules, evidence, reasoning path, gate) · learning.py (confidence, attribution, reports)
              trace.py (trace + graph) · pipeline.py (analysis + feedback) · simulation.py · audit.py · store.py
              document_extraction.py · scenarios.py · main.py
backend/tests/  23 tests     frontend/src/  App.jsx · components/{Inspector,Graph,Learning}.jsx
docs/  sample_decision_trace.json · PITCH.md        sample_data/  synthetic PDFs
```
