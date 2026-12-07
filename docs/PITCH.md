# Pitch & demo guide

## One-line pitch
"Most AI systems tell you *what* they decided. TrustChain tells you *why*, *how sure it is*, and — after reality answers — *whether it was right and which stage got it wrong*, then trusts itself accordingly."

## 3-minute script
| Time | Show | Say |
|---|---|---|
| 0:00 | Overview, run **Amount mismatch** | "A normal engine stops at ESCALATE. Ours records the whole trail." |
| 0:30 | Reasoning path → Evidence graph, hover the conflict | "Every step cites evidence IDs; hover traces a conflict back to the source PDF. The JSON trace is hash-verified." |
| 1:00 | Run **Scanned invoice, amount mis-read** → Outcome: wrong, field corrected | "Replay with the corrected value flips the decision, so the error is attributed to extraction, verified, not guessed. Confidence drops 79 → 63%." |
| 1:40 | Run **Matched invoice** ×2 marking wrong, third run | "The system learned its approvals are unreliable and now refuses to auto-approve. Confidence changes behaviour." |
| 2:10 | Learning → Simulate 60 cases | "Brier score falls; we measure calibration instead of claiming it. It found AMOUNT_MATCH is right only ~50% of the time and suggests a 2% tolerance, as a suggestion for a human." |
| 2:45 | Audit chain → tamper demo | "Everything, including learning updates, is hash-chained." |

## Likely judge questions
* **Is confidence real or decorative?** Beta posterior; prior from evidence quality, updated by outcomes; reported with interval, status, Brier and reliability chart; it gates auto-approval.
* **Why not let an LLM decide?** Auditability. Rules decide; LLM output is only accepted if grounded verbatim in source text.
* **Is the simulator cheating?** Cases run through the real engine; only ground truth is hidden. Labelled synthetic and not claimed as accuracy.
* **What about cold start?** The UI shows PRIOR ONLY until outcomes exist.
* **How does it generalise?** Swap the rule set and extractors; trace schema, confidence, graph, learning and attribution are domain-agnostic.
* **Weaknesses?** Pattern-level learning, synthetic data, single-instance SQLite, no auth (see README).
