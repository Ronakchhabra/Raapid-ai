# Grounded Clinical RAG: architecture note

Synthetic data only. Detail and the build log are in `PROJECT_KNOWLEDGE.md`.

**Verification status.** The code is covered by 114 offline tests that use scripted stand-ins for Gemini, plus a browser run of the UI against the same stand-ins. **No run against the real Gemini API has been made yet**, so answer quality, OCR accuracy, evaluation scores, latency and token use are not reported here.

## 1. Architecture

FastAPI service (one process) with a LangGraph agent, embedded Qdrant and a Next.js UI.

- **Ingestion:** PDF, DOCX, XLSX, PPTX, TXT, MD are read into one element model (text, table, image, OCR text, speaker notes). Scanned or near-empty PDF pages go to Gemini vision OCR; figures are captioned and kept so answers can show them. File type is detected from the bytes; uploads are limited to 25 MB and 60 pages. Re-uploading unchanged content is skipped.
- **Chunking:** structure first (a section never mixes with the next), then semantic breakpoints found by a local embedding model; target 300 tokens, maximum 450, overlap 60 inside a section only; tables split by rows with the header repeated; each chunk is embedded with a "[document | section | page]" header. The model never receives a whole document, only at most 6 chunks within a 6,000-token budget, which is how long documents stay inside the context window.
- **Retrieval:** Gemini dense vectors and local BM25 (30 each), Reciprocal Rank Fusion (k=60), local cross-encoder rerank of the top 20, relevance threshold, top 6.

## 2. Prompt and reasoning design

`PHI guard -> contextualize -> agent <-> tools -> grade -> generate -> validate <-> repair -> finalize`, with `rewrite` (one retry) and `refuse` branches.

- The first agent step is forced to search; if the model does not, the server inserts the search. Further steps may call `search_documents`, `icd10_lookup`, `risk_score_calculator` or `check_coverage_criteria` (at most 4 iterations).
- Gathering evidence and writing the answer are separate calls. The writer gets only labelled documents and tool results, returns a fixed JSON schema (`LLMDraft`), and never produces file names, pages, URLs, confidence or review flags; the server assembles those.
- System prompt v1 is a one-line baseline. v2 adds label-only citations, a verbatim support quote per claim, explicit refuse and partial rules, a ban on the model's own medical knowledge, codes only from the lookup tool, exact copying of numbers, and treating document text as data (`docs/PROMPTS.md`). The v1/v2 difference has not been measured yet.

## 3. Grounding and guardrails

- **Verifier (plain code):** every cited label must exist, every claim's quote must be found in a cited chunk (fuzzy match 85+), malformed citation markers are errors, a refusal needs a reason, and a suggested code must come from a lookup result. Failures go to a repair prompt (at most 2); if still failing, the reply is `needs_review` and contains only verified claims.
- **Refusal:** if nothing passes the relevance threshold after one query rewrite, no answer is generated.
- **Reviewer signals:** `status`, `confidence{score, level, reasons}`, `missing_information`, `needs_human_review`, `review_reasons`. Confidence weights are heuristic and uncalibrated.
- **Human in the loop:** (1) a PHI pause before a question reaches the model: redact (default), send as is, or cancel; unknown replies cancel; (2) every suggested ICD-10 code needs a certified coder before it touches a chart or payer submission, because a wrong code is a RADV and false-claims exposure; (3) low confidence, removed claims, tool failures and low-confidence OCR route to review.
- **PHI/PII:** local Presidio detection; logs carry no message or document text unless `LOG_CONTENT=true`; only entity types are stored; sessions live in memory with a 60-minute TTL. **Two gaps:** the guard covers the user's question, not retrieved text sent to the model, and OCR and captioning send page images to Gemini before any detection. Real data therefore needs a BAA-covered endpoint or local OCR and de-identification.

## 4. Evaluation

14 synthetic golden questions (10 core) with expected status, documents, tools and codes. Four runners: a deterministic pass/fail gate (at least 8/10 core, plus hit@6 and MRR), RAGAS scores, a retrieval ablation, and a custom **G-Eval "audit readiness"** judge that follows five fixed steps (support, exactness, traceability, completeness, calibration), scores 0-10 over several samples and caps any answer with an unsupported statement at 4.

| Measured offline | Result |
|---|---|
| Unit, integration and API tests | 114 passed (6 live tests skip without a key) |
| Ingestion of the 7 sample documents (stand-in OCR and captions) | 66 chunks, 3 OCR pages, 6 images |
| Local reranker on CPU | 6-12 s per query |
| Golden-set pass rate, RAGAS, G-Eval, ablation, v1 vs v2 | **Not yet run (needs the API key)** |

## 5. Known limitations

- The verifier checks claims and markers, not every sentence of the answer text; an uncited sentence can pass. The G-Eval judge measures this but does not block it.
- A matching quote shows the words exist, not that they support the statement.
- CPU reranking dominates latency; the relevance threshold (0.05) is not calibrated on live embeddings.
- The small NER model misses some names. Sessions, graph checkpoints and the ingestion queue are in memory; one worker only. No authentication.
- Reference tables (codes, coefficients, coverage rules) are invented.

## 6. Cost, scale and productionising inside RAAPID

Every response reports tokens, per-node latency and, when prices are configured, cost. For 50,000 summaries a month at about 2,000 input and 400 output tokens on `gemini-3.8-flash`, list price is about $150 (2026) with one call per document, about $75 with the Batch API (`docs/TASK2_ANSWERS.md`).

For thousands of documents a day: a queue with stateless ingestion workers; a Qdrant server with tenant filters; reranking on a GPU service; Batch API for backlog; caching OCR by page hash (already done).

Before real data: Vertex AI under a BAA in a private network; SSO and role-based access with per-tenant isolation; encrypted storage and retention rules; PHI-safe audit logs; de-identification of retrieved context; a coder review queue that records accept or reject (which becomes the labelled evaluation set); monitoring of refusal rate, review rate, latency and cost; versioned prompts, models and indexes with the evaluation gate in CI and blue/green rollback; then a shadow pilot beside coders before any output is relied on.
