# Walkthrough video script (7 to 8 minutes)

Before recording: leave the access codes blank and set `GENERAL_FALLBACK=false` (so the refusal is a plain one),
`make dev`, wait until all seven documents show **ready**, and
run `make eval`, `make ragas`, `make geval` and `make ablation` once. Rehearse every question: only say what the
screen shows.

| Time | Show | Say |
|---|---|---|
| 0:00 (30 s) | Title, then the diagram in PROJECT_KNOWLEDGE.md | The problem: answers over charts and policies must be traceable, and unsupported answers are a risk |
| 0:30 (90 s) | In the sidebar delete `02_handwritten...pdf` and `07_coding...pptx`, upload them again; watch the status pills; ask the E03 question and open its citation | OCR for the handwritten page, captions for figures, one chunk model for all formats |
| 2:00 (120 s) | "Does the endocrinology patient meet the Northwind CGM coverage criteria? Cite the criteria." Open citations and Details; then the same query in `http://127.0.0.1:8000/docs` on `/api/query` | Tool calls, citations assembled by the server, confidence and review flags, schema JSON |
| 4:00 (45 s) | "On the monofilament foot exam, how many sites had absent sensation on the left foot?" Enlarge the image | Image captions are searchable and citable |
| 4:45 (45 s) | "What is the recommended metformin dose for patients with an eGFR below 30?" | Refusal with missing information instead of model memory |
| 5:30 (45 s) | "What was the most recent potassium value for MRN SYN-100487 and was it flagged?" Show the dialog and the redacted preview, choose **Send as is**; repeat and choose **Redact and continue** | The human decides; redaction protects the identifier but can stop the lookup, which is the real trade-off |
| 6:15 (45 s) | New session: "What medications were changed at the endocrinology visit?" then "Why was the one that was stopped discontinued?" | Follow-ups are rewritten into standalone questions |
| 7:00 (60 s) | Terminal: `make eval` table; the RAGAS, G-Eval and ablation reports; the prompt skills (`app/skills/`) and the MCP tool server | The measured results, the E14 difference between v1 and v2, the ablation finding about the reranker, and the custom audit-readiness metric |
| 8:00 (30 s) | Limitations section | Uncited sentences can pass the code verifier; PHI in retrieved text; what comes first in production |
