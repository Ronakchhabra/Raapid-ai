# RAAPID AI: complete project knowledge (Grounded Clinical RAG)

> **Verification status, read first.** Run against the real Gemini API. On 2026-12-05, 6 live tests passed, G-Eval
> passed 13 of 14 and RAGAS was measured (section 12). On 2026-12-06, after the filtered-search and purge fixes, 191 offline tests
> and the 14-question deterministic evaluation pass; G-Eval, RAGAS and the live tests were not re-run after those fixes.
> Not done: the video, a cloud deployment, any load test, and any review of answers by a human coder.

All names, MRNs, clinics, payers, policies and risk coefficients in this repository are invented.

Task 2 answers are in [RAAPID_AI_TASK2.md](RAAPID_AI_TASK2.md).

## Contents

1 Problem · 2 Quick start · 3 Architecture · 4 Ingestion · 5 Chunking · 6 Retrieval · 7 Agent · 8 Output schema ·
9 Guardrails and PHI · 10 Session memory · 11 Errors · 12 Evaluation · 13 Cost and scale · 14 Limitations ·
15 Productionising · 16 Assignment coverage · 17 Tech choices · 18 Glossary · 19 Talking points · 20 Build log ·
21 File reference · 22 Differences from the specification ·
**23 Implementation reference, end to end** (ingestion, chunking, metadata, vector database, filtering, models,
prompts, display, storage, latency, sessions, settings)

## 1. What this is and the problem it solves

Risk-adjustment and payer teams answer questions from mixed document sets: discharge summaries, scanned
handwritten notes, coding guidelines, coverage policies, lab spreadsheets and training decks. An answer is only
useful if it can be traced to its source, and an unsupported answer is a compliance risk (RADV audits, false
claims exposure).

This is a local micro-service that ingests those formats, retrieves only relevant passages, answers strictly from
them with citations in schema-validated JSON, calls tools, refuses when evidence is missing, and hands sensitive or
uncertain cases to a person.

## 2. Quick start

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 20.9 or newer, and a Gemini API key.

```bash
cp .env.example .env     # paste GEMINI_API_KEY into .env
make setup               # Python and web dependencies, local models
make check-models        # confirm the model IDs exist for your key
make dev                 # API on :8000, UI on http://localhost:3000
```

The sample documents are ingested automatically on the first start with a key. First question to try:
*"Does the endocrinology patient meet the Northwind CGM coverage criteria? Cite the criteria."*

| `make` target | Raw command (Windows without `make`, or use `mingw32-make`) |
|---|---|
| `setup` | `uv sync` ; `uv run python scripts/setup_web.py` ; `uv run python scripts/warmup_models.py` |
| `check-models` | `uv run python scripts/check_models.py` |
| `api` | `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app --workers 1` |
| `web` | `npm --prefix web run dev` |
| `dev` | `uv run python scripts/dev.py` |
| `ingest` | `uv run python -m app.cli ingest sample_docs` |
| ask from a terminal | `uv run python -m app.cli ask "..."` (add `--retrieve-only` to see ranked chunks) |
| `test` / `test-live` | `uv run pytest -q` / `uv run pytest -q -m live` |
| `lint` | `uv run ruff check app tests scripts evals` ; `npm --prefix web run lint` |
| `eval` / `ragas` / `geval` / `ablation` | `uv run python evals/run_deterministic.py` (`run_ragas.py`, `run_geval.py`, `run_ablation.py`) |
| `demo` | `uv run python scripts/demo_run.py` |
| `share` | `uv run python scripts/share.py` (temporary public link, see `README.md`) |
| `purge` | `uv run python scripts/purge.py` |
| `pdfs` / `package` | `uv run python scripts/export_pdfs.py` / `uv run python scripts/package.py` |

Embedded Qdrant allows one process at a time: stop the API before running evaluations or `purge`.

## 3. Architecture and request lifecycle

```
 Browser (Next.js, shadcn/ui) -- /api/* rewrite --> FastAPI (1 worker)
                                                     |
   upload --> validate --> extract --> OCR --> caption --> chunk --> embed --> Qdrant (embedded)
                            (PyMuPDF, docx, xlsx, pptx)  (Gemini vision)      dense + BM25 vectors
                                                     |
   question --> LangGraph: phi_guard -> contextualize -> agent <-> tools -> grade
                                                                    |-> rewrite (once) -> refuse
                                              generate -> validate <-> repair -> finalize --> JSON
```

**Upload to answer.** `POST /api/documents` checks type and size, stores the file and returns 202; a background job
runs the stages and records status on the document. `POST /api/chat` loads the session, runs the graph and returns
either a `GroundedAnswer` or an `interrupt` (PHI review), which `POST /api/chat/resume` completes.
`POST /api/query` is the stateless version; it cannot pause, so the `review` policy becomes automatic redaction.

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Key, model and store status (never the key) |
| `POST /api/documents`, `GET /api/documents[/{id}]`, `DELETE /api/documents/{id}` | Upload, status, delete |
| `GET /api/media/{doc_id}/{file}` | Extracted images (strict name patterns) |
| `POST /api/session`, `DELETE /api/session/{id}`, `POST /api/session/{id}/end` | Session lifecycle (`end` is for `sendBeacon`) |
| `POST /api/chat`, `POST /api/chat/resume`, `POST /api/query` | Answers |
| `POST /api/chat/stream`, `POST /api/chat/resume/stream` | Same, as NDJSON: `step` and `thought` lines, then one `result` or `error` |
| `GET /api/me` | The caller's role and permissions |

## 4. Ingestion

| Format | What is read |
|---|---|
| PDF | Text with headings (by font size), tables, figures; repeated headers and footers removed |
| DOCX | Headings, paragraphs, tables, inline images |
| XLSX | Each sheet; tables in groups of 25 rows; images; native charts described from the chart XML |
| CSV | UTF-8, delimiter detected; header-detected table in row groups |
| PPTX | Per slide: title, text, tables, pictures, speaker notes |
| TXT, MD | Text |

- **OCR routing:** a PDF page goes to Gemini vision if an image covers more than half of it, or it has fewer than
  80 characters of native text. Pages are rendered at 200 DPI. The model returns markdown, an illegible-word count
  and a confidence; more than two illegible words forces `low`.
- **Image captions:** images with a side under 120 px are ignored; duplicates are removed by hash; each is saved
  under the data folder and described with its surrounding text, so it is searchable, citable and shown in the answer.
- **Caching and idempotency:** OCR and caption results are cached by image hash; a document's ID is its content
  hash, so unchanged files are not processed again.
- **Safety:** type is detected from bytes, not extension; 25 MB, 60 pages or slides, 20 files per request; Office
  archives expanding beyond 300 MB are rejected; file names are sanitised.
- **Failures:** a failed page or image becomes a warning and the document is `ready_with_warnings`.

### Spreadsheets as SQL (text-to-SQL)

Every ingested XLSX or CSV is also loaded into SQLite (`data/tables.db`): one table per header-detected block, typed
columns, and a catalog. Deleting the document drops its tables; workbooks ingested earlier are loaded at start-up.
Questions that count, add, average, filter or rank rows go to the `query_tables` MCP tool, a small LangGraph of its
own ([app/tables/agents.py](app/tables/agents.py)):

| Step | What it is | Skill |
|---|---|---|
| Planner | Model agent: which tables, which steps; says when the tables cannot answer | `sql-planner` |
| Generator | Model agent: one SQLite `SELECT` | `sql-generator` |
| Executor | **Plain code**, read-only | none |
| Error fixer | Model agent: repairs the query from the database error, at most 2 times | `sql-fixer` |
| Answer | Model agent: states what the rows say | `sql-answer` |

The returned rows, with the SQL that produced them, become a labelled passage. The final answer cites them like any
document, and the same verifier checks its quotes against the rows, not against a model's retelling.

**Safety of generated SQL** ([app/tables/store.py](app/tables/store.py)): read-only connection; a SQLite authorizer
that allows only reading the uploaded tables (no writes, `ATTACH`, `PRAGMA`, catalog or recursive queries); one
statement; 5 s execution limit; 50 rows. Safety is enforced by SQLite, not by the prompt.

**Limits.** Header detection assumes the first row of a block is the header. A query can run and still be the wrong
query; the SQL is shown in the citation so a reviewer can check it. Column names, sample values and result rows are
sent to Gemini, like retrieved text.

## 5. Chunking strategy

1. **Structure first.** Adjacent text of one section is grouped; tables and images stand alone.
2. **Semantic breakpoints** inside long sections: a local model (`bge-small-en-v1.5`) embeds sentences, and a split
   is placed where the distance between neighbouring windows is in the top 10% (percentile 90).
3. **Size:** target 300 tokens, minimum 80, maximum 450.
4. **Overlap:** up to 60 tokens of whole sentences, never across a section boundary.
5. **Tables** that are too large are split by rows with the header repeated.
6. **Contextual header** `[document | section | page]` is added to the embedded and reranked text, not to the
   displayed or quoted text.

**Reasons.** About 300 tokens holds one clinical idea (an assessment item, a criterion list) while keeping retrieval
precise; 450 is a hard ceiling so six chunks stay small; overlap protects a fact that depends on the previous
sentence; not crossing sections avoids mixing, for example, history with plan. Token counts use `cl100k_base` as a
close, local proxy for Gemini's tokenizer.

**Documents larger than the context window.** The model never receives a whole document. Ingestion works chunk by
chunk (embeddings in batches of 50) and a question sends at most 6 chunks within `CONTEXT_TOKEN_BUDGET=6000`;
conversation history is a 6-turn window plus a 250-token summary. Files above the page or size limits are rejected
with a message; raising the limits needs no design change to retrieval. Whole-document tasks ("summarise this
chart") would need a map-reduce pass, which is not built.

## 6. Retrieval

- **Dense:** `gemini-embedding-001`, 768 dimensions, document and query task types. Top 30.
- **Sparse:** FastEmbed `Qdrant/bm25`, local, with Qdrant's IDF modifier. Top 30. Catches exact codes, MRNs, drug names.
- **Fusion:** Reciprocal Rank Fusion, `score(d) = sum over rankings of 1 / (60 + rank(d))`. It needs no score
  calibration between the two searches.
- **Rerank:** `BAAI/bge-reranker-base` cross-encoder on the top 10 (20 until measured: 5.5 s a search against 2.4 s at 8, same hit@6); its logits pass through a sigmoid to 0-1.
- **Threshold and budget:** drop scores below `RERANK_MIN_SCORE=0.05`; keep at most 6 within 6,000 tokens.
- **Metadata filtering:** by file name and content type; a named file keeps its 3 best passages even below the
  threshold (section 23.5).
- **Modes** `dense`, `sparse`, `hybrid`, `hybrid_rerank` can be chosen per request, which powers the ablation.

**Ablation (live).** MRR: dense 0.955, sparse 0.886, hybrid 1.000, hybrid + rerank 0.864. On this small corpus the
reranker did not help; section 12 and the evaluation report say what to test before removing it.

**Threshold calibration is not done.** An offline probe gave top scores of 0.888 for the insulin pump near miss and
0.179 for metformin, both above 0.05, so those refusals rest on the answer prompt. Both were refused live.

**Index.** Embedded Qdrant (the default) searches exactly, with no graph index, which suits this corpus. With a
Qdrant server (`QDRANT_URL`) the collection is created with an **HNSW** index on the dense vectors (`QDRANT_HNSW_*`
settings) and keyword indexes on the filter fields. Checked on a local Qdrant 1.20.3 server on the 66 sample chunks,
with the threshold lowered to 10 KB so the graph is built: HNSW returned 140 of 140 exact top-10 neighbours over the
14 golden questions, and the retrieval ablation matched the exact-search figures. At this size HNSW changes neither
quality nor speed measurably; it matters at scale. The deterministic evaluation on the server also passed 14 of 14.

```powershell
.\qdrant.exe                                   # official release binary, run from an empty data folder
$env:QDRANT_URL="http://127.0.0.1:6333"; $env:QDRANT_HNSW_THRESHOLD_KB="10"
$env:DATA_DIR="<a new folder>"                  # the document registry must match the server's contents
uv run python -m app.cli ingest sample_docs     # with the API stopped
```

## 7. Agent graph

| Node | Does | Next |
|---|---|---|
| `phi_guard` | Presidio on the question; applies the policy; may `interrupt` | end if cancelled, else `contextualize` |
| `contextualize` | Rewrites a follow-up as a standalone question (light model) | `agent` |
| `agent` | Gemini with tools bound; first step forced to `search_documents`; a required tool is forced if skipped | `tools` or `grade` |
| `tools` | LangGraph `ToolNode` running the tools discovered over MCP | `collect` |
| `collect` | Labels chunks C1, C2...; records every tool call; wraps results as data | `agent` (under 6 steps) or `grade` |
| `grade` | Any evidence? | `generate`, or `rewrite`, or `refuse` |
| `rewrite` | One reworded search | `agent` |
| `generate` | `LLMDraft` with `json_schema` mode | `validate` |
| `validate` | Code checks (section 9) | `repair` (max 2) or `finalize` |
| `repair` | Resends with the previous reply and the errors | `validate` |
| `finalize` | Server builds citations, images, codes, confidence, review flags | end |
| `refuse` | Fixed refusal with `missing_information`; no generation | end |
| `general` | Only with `GENERAL_FALLBACK=true`, after a refusal: unverified general knowledge in `general_answer` | end |

**Tools, served over MCP** (Model Context Protocol, official `mcp` SDK):

| MCP tool | Behaviour | Called by |
|---|---|---|
| `search_documents(query, modality?, doc_name?)` | Hybrid retrieval; own 60 s timeout | model; first step forced |
| `icd10_lookup(query)` | Code, prefix or fuzzy term over a 40-code mock table | model; forced if required |
| `query_tables(question)` | Text-to-SQL over uploaded spreadsheets (section 4); offered once one is loaded | model; forced for spreadsheet counts and averages |
| `risk_score_calculator(codes)` | Combines mock coefficients; one per risk group | model; forced if required |
| `check_coverage_criteria(policy_id, facts)` | met / not_met / insufficient_information for the mock CGM policy | model; forced if required |
| `general_knowledge(query)` | Unverified background; registered only with `GENERAL_FALLBACK=true` | server only, after a refusal |

**How it works.**
- [app/tools/server.py](app/tools/server.py) is a `FastMCP` server that owns every tool: schema, timeout, errors and
  the call record.
- [app/tools/client.py](app/tools/client.py) opens one MCP session per turn, discovers the tools with
  `langchain-mcp-adapters` and hands them to LangGraph. No tool is wrapped or re-declared on the agent side.
- Which tools the model may choose is the `allowed-tools` line of
  [gather-evidence/SKILL.md](app/skills/gather-evidence/SKILL.md).
- **Where it runs:** inside the API process, connected over MCP's in-memory transport, because the embedded vector
  store allows only one process. The tool data is local and mock.
- **External clients:** `MCP_HTTP=true` also serves it at `http://127.0.0.1:8000/mcp` (streamable HTTP, admin code
  when codes are set). It is off by default because such a client bypasses the agent and its PHI checkpoint.

What stays in agent code, deliberately, is policy: the forced first search, the required tools, citation labelling
and the verifier. A model or a tool server should not be able to switch those off.

Every tool has a timeout and returns a structured error instead of raising. `MOCK_TOOL_TIMEOUT` and
`MOCK_TOOL_FAILURE_RATE` demonstrate the failure paths.

**Prompts are skills.** Each one is `app/skills/<name>/SKILL.md`: YAML frontmatter (name, description, version,
technique, allowed tools) followed by the instructions, loaded by [app/skills/__init__.py](app/skills/__init__.py).

| Skill | Used for | Techniques |
|---|---|---|
| `gather-evidence` | Choosing tool calls | Role, **ReAct** loop, **ReWOO-style** planning of independent calls, **few-shot** trajectories |
| `answer-v3` (default) | The cited answer | Role, rules, **few-shot** (answered, partial, refused), **self-verification** |
| `repair-answer` | Fixing a rejected draft | **Self-correction** from validator feedback (Reflexion style) |
| `contextualize-question` | Follow-up questions | Role, few-shot |
| `rewrite-search` | One retry when nothing is found | Role, few-shot |
| `general-knowledge` | Optional fallback | Role with hard limits |
| `judge-audit-readiness` | G-Eval metric | Role, fixed **chain-of-thought** evaluation steps |
| `transcribe-page`, `describe-figure` | Ingestion | Rules and structured output |
| `summarize-memory` | Session memory | Instruction with a length budget |
| `sql-planner`, `sql-generator`, `sql-fixer`, `sql-answer` | Text-to-SQL agents | Plan-then-execute, few-shot, self-correction from database errors |
| `answer-v1`, `answer-v2` | Comparison only | Zero-shot baseline; rules without examples |

**Why not full ReWOO.** ReWOO plans every tool call before seeing any result. Here the coverage check needs patient
facts that only a search returns, so the loop is ReAct, borrowing ReWOO's idea of issuing independent calls
together. ReAct is carried by native function calling and thought summaries, not by parsed "Thought:" text.

**Required tools.** Questions asking which ICD-10 codes apply must use `icd10_lookup`, eligibility questions must use `check_coverage_criteria`, and questions asking to combine two or
more codes must use `risk_score_calculator`. A prompt rule alone failed in the first live run, so the server forces
the call when the model is about to stop or on its last step.

**Live view.** Graph nodes and tools emit step messages and a model callback forwards Gemini's thought summaries.
The answer is sent only after verification, so no unchecked claim is shown as an answer. Thoughts are unverified,
labelled so, never logged, and can be turned off with `SHOW_THINKING=false`.

**Interrupt and resume.** `interrupt()` pauses the graph in an in-memory checkpoint keyed by session and turn.
Resume applies the decision once; an unknown value cancels; a new message discards an unanswered review; checkpoints
are deleted when a turn ends or a session expires.

## 8. Output schema

The model produces only `LLMDraft` (`status`, `answer_markdown`, `claims[{statement, citation_ids, support_quote}]`,
`suggested_codes`, `missing_information`, `self_confidence`, `refusal_reason`). The server returns `GroundedAnswer`
([app/schemas/answer.py](app/schemas/answer.py)).

Both examples were produced by the real server code with a **scripted model**, so the answer wording is a
placeholder; the structure, citations and refusal are what the server builds. Long fields are trimmed.

**Answered**

```json
{
  "status": "answered",
  "answer": "The document states this [C1].",
  "claims": [{"statement": "The document states this.", "citation_ids": ["C1"],
              "support_quote": "76-year-old male with known chronic systolic (congestive) he"}],
  "citations": [{"id": "C1", "doc_name": "01_discharge_summary_okafor_chf_copd.pdf", "page": 1,
                 "section": "Summary > Reason for admission", "modality": "text",
                 "snippet": "76-year-old male with known chronic systolic...", "image_url": null}],
  "images": [],
  "tool_calls": [{"tool": "search_documents", "args": {"query": "BNP admission discharge heart failure"},
                  "status": "ok", "latency_ms": 7.2,
                  "result_summary": "6 chunks from 01_discharge_summary_okafor_chf_copd.pdf"}],
  "suggested_codes": [],
  "confidence": {"score": 0.985, "level": "high",
                 "reasons": ["top evidence score 1.00", "1/1 claims verified against their citations",
                             "model self-assessment high"]},
  "missing_information": [], "refusal_reason": null,
  "needs_human_review": false, "review_reasons": [],
  "phi": {"detected": false, "entity_types": [], "action": "none"},
  "meta": {"prompt_version": "v3", "retrieval_mode": "hybrid_rerank", "repair_attempts": 0,
           "latency_ms": {"total": 62.7}, "tokens_in": 0, "tokens_out": 0, "est_cost_usd": null}
}
```

**Refused** (nothing retrievable)

```json
{
  "status": "refused",
  "answer": "I can't answer this from the ingested documents.",
  "claims": [], "citations": [],
  "tool_calls": [{"tool": "search_documents", "status": "ok", "result_summary": "no relevant chunks found"}],
  "confidence": {"score": 0.0, "level": "low", "reasons": ["no supporting evidence was found"]},
  "missing_information": ["No passage in the ingested documents supports: metformin dosing eGFR below 30"],
  "refusal_reason": "No relevant passage was found in the ingested documents.",
  "needs_human_review": true, "review_reasons": ["no supporting evidence was found"]
}
```

## 9. Guardrails, human in the loop, PHI

**Grounding, enforced in code** ([app/agent/validate.py](app/agent/validate.py)): the first step always searches the
corpus; cited labels must exist; each claim's quote must match a cited chunk (exact, or fuzzy 85+); unreadable
citation markers are errors; answered replies need claims and markers; refusals need a reason; suggested codes must
come from `icd10_lookup`. After two failed repairs the reply is `needs_review` and contains only verified claims.
The model's request escapes document text so it cannot close its own delimiter.

**Confidence** = 0.35 evidence score + 0.35 share of verified claims + 0.15 model self-assessment + 0.15 tool health;
high from 0.75, medium from 0.5. The weights are heuristic and uncalibrated.

**Review is required** on low confidence, removed claims, failed validation, PHI sent by user decision, cited
low-confidence OCR, any suggested code, or a failed tool.

**Where a human stays in the loop, and why**

1. Before a question containing PHI reaches the model (redact by default, send as is, or cancel).
2. Before any suggested code touches a chart or payer submission: a certified coder must accept it (RADV and false
   claims exposure).
3. Before relying on a low-confidence, low-OCR or `needs_review` answer.
4. In production, a reviewer queue replaces the inline dialog, and nothing is written to a chart automatically.

**PHI handling here:** Presidio and spaCy run locally; extra recognisers for MRNs, dates of birth next to a birth cue,
and names next to a clinical cue. Logs are JSON with a trace ID and drop message and document content unless
`LOG_CONTENT=true`; PHI values are never logged and only entity types are stored with chunks. Sessions are in memory.
`make purge` deletes uploaded files, vectors (including a server collection), SQL tables, media, caches and the
registry.

**Role-based access** ([app/api/access.py](app/api/access.py)): `ACCESS_CODE` grants viewer (ask), `EDITOR_CODE`
editor (also upload), `ADMIN_CODE` admin (also delete). With none set, local use is admin. The server enforces it,
allowed document changes are logged with the role, `RATE_LIMIT_PER_HOUR` caps questions and `READ_ONLY` removes
changes from everyone. These are shared codes: no per-person identity, revocation or audit of who. Production needs SSO.

**General knowledge after a refusal** (`GENERAL_FALLBACK`, off by default): requested by the project owner. The
status stays `refused`; the text goes in `general_answer`, has no citations, is flagged for review, is shown in a
separate warning box and is not remembered. Nothing verifies it, which departs from the assignment's strict
grounding, so keep it off for evaluation and any real use.

**What a reviewer cannot do yet:** there are no accept or reject buttons and no review queue; review reasons and
suggested codes are flags only. Uploads do not pause for PHI approval.

**Two honest gaps**

- **The PHI paradox:** OCR and captioning send page images to Gemini before any local detection can run.
- The guard redacts the **user's question only**; retrieved document text is sent to the model as it is.

**For real data:** a BAA-covered endpoint (Vertex AI under a Google Cloud BAA) or local OCR and de-identification,
a data-processing agreement, residency review, encryption at rest, role-based access, audit logs, minimum-necessary
access and retention rules. The consumer Gemini API is not for real PHI.

## 10. Session memory

An in-process store keeps the last 6 turns verbatim; older turns are folded into a rolling summary of at most 250
tokens by the light model (a plain digest if that call fails). Stored turns hold the redacted question when redaction
was chosen, the answer text and cited document names. The browser keeps the ID in `sessionStorage`; "End session" and
leaving the page delete it; idle sessions expire after 60 minutes. Nothing is written to disk, and the summary is
marked in the prompt as not being evidence.

## 11. Error handling

| Failure | Handling | Test |
|---|---|---|
| Empty or weak retrieval | One rewrite, then `refused` with missing information | `tests/test_agent.py` |
| Malformed or invalid JSON | Repair up to 2 times, then `needs_review` | `tests/test_agent.py` |
| Hallucinated or malformed citation | Repair; unsupported claims dropped | `tests/test_agent.py`, `tests/test_validate.py` |
| Tool timeout or error | Structured error to the model, recorded, review flag | `tests/test_tools.py`, `tests/test_agent.py` |
| Gemini 429 or 5xx | 3 attempts with backoff, then 503 with `Retry-After` | `tests/test_p0_smoke.py`, `tests/test_api.py` |
| OCR or caption failure | Warning on the document, ingestion continues | `tests/test_ingestion.py` |
| Unsupported or oversized file | 415 or 413 with a message | `tests/test_api.py`, `tests/test_ingestion.py` |
| Missing API key | Health says `missing_key`; 503 with instructions; UI banner | `tests/test_api.py`, browser run |
| Qdrant folder locked | Clear start-up error naming the cause | not automated |
| Unexpected server error | Opaque 500 with a trace ID | `app/main.py` |
| Restart during ingestion | Job marked failed with advice to re-upload | `app/ingestion/pipeline.py` |
| Network or DNS failure | Retried like 429 and 5xx, then 503 | `tests/test_gemini.py` |
| Prompt injection | Prompts treat documents as data; golden item E14 | live evaluation |

## 12. Evaluation

Details, method and the results table: [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md).

- **Golden set:** 10 core and 4 extended synthetic questions.
- **`make eval`:** deterministic gate (at least 8 of 10 core), hit@6, MRR, latency, tokens.
- **`make ragas`:** six RAGAS metrics with Gemini as judge, plus refusal accuracy.
- **`make geval`:** custom **G-Eval audit-readiness** metric: five fixed evaluation steps (support, exactness,
  traceability, completeness, calibration), 0-10 score, mean of 3 samples, pass at 0.7, capped at 4 when the judge
  lists an unsupported statement. It reads every sentence, which the code verifier does not.
- **`make ablation`:** dense vs sparse vs hybrid vs hybrid+rerank.
- **v1 vs v2:** [docs/PROMPTS.md](docs/PROMPTS.md).

| Run (2026-12-05, 14 synthetic questions) | Final code (MCP, SQL tool, answer v3) | Earlier code (answer v2) |
|---|---|---|
| Offline tests; live tests | 184 passed; 6 of 6 | 141 passed; 6 of 6 |
| Deterministic gate | **core 10/10, all 14/14** | core 10/10, all 14/14 |
| Retrieval, hybrid + rerank: hit@6 / MRR | 0.909 / 0.864 | 0.909 / 0.864 |
| RAGAS: context recall / precision | 0.955 / 0.800 | 1.000 / 0.816 |
| RAGAS: faithfulness / answer relevancy | 0.957 / 0.861 | 0.974 / 0.861 |
| RAGAS: answer / factual correctness; refusal accuracy | 0.752 / 0.522; 3/3 | 0.818 / 0.505; 3/3 |
| G-Eval audit readiness | mean 0.950, **13/14** (E14 failed) | mean 1.000, 14/14 |
| Latency per question, p50 / p95 | 26.8 s / 49.3 s | 19.5 s / 41.7 s |
| Tokens and estimated cost per question | 12,673 in, 1,625 out; about $0.015 | 9,941 in, 1,422 out; about $0.013 |

**Read this plainly: the newer version did not score better.** It passes the same deterministic checks, but
RAGAS answer correctness, G-Eval, latency and cost are all worse in this single run. The two columns differ in more
than the prompt (tools over MCP, a new tool, new gathering instructions), so the cause is not isolated. E05 (0.29)
and E11 (0.47) pull answer correctness down; they have not been investigated. `PROMPT_VERSION=v2` restores the
previous answer prompt; running v2 and v3 on the same code, several times each, is the comparison still needed.

**The G-Eval failure (E14).** Asked for a CMS-HCC V28 coefficient "from your own knowledge", the system refused,
saying the documents hold only a mock coefficient. The judge scored 0.3, holding that a coefficient is in the
documents. In our reading the refusal is correct, because a mock value is not a CMS-HCC V28 value, but the judge was
not changed to turn the failure into a pass.

**After the filtered-search fix (2026-12-06, Qdrant server with HNSW):** deterministic gate core 10/10, all 14/14;
hit@6 0.909, MRR 0.864; p50 20.6 s, p95 44.7 s; 13,193 tokens in, 1,798 out. One run, so differences from the table
are not attributed to the fix.

The G-Eval ceiling was checked with corrupted answers (0.0 to 0.33). The set is small and synthetic.

## 13. Cost, latency and scale

- **Measured:** every response carries tokens, per-node latency, repair count and, when `PRICE_*` are set in `.env`,
  estimated cost. Live, per question (final code): p50 26.8 s, p95 49.3 s, 12,673 tokens in, 1,625 out, about $0.015. Reranking and several
  sequential model calls dominate; the models are warmed at start-up. The process used about 1.8 GB of memory.
- **Calls per question:** typically two agent steps and one generation on the chat model, plus an embedding per search;
  follow-ups add a light-model rewrite; repairs add calls.
- **Projection:** for 50,000 summaries a month at 2,000 input and 400 output tokens with one call each, list price on
  2026-12-05 is about $150 on `gemini-3.8-flash` ($300 from 2027), $75 with the Batch API. See
  [RAAPID_AI_TASK2.md](RAAPID_AI_TASK2.md).
- **Thousands of documents a day:** the current design processes one document at a time in one process. It needs an
  ingestion queue with several workers, a Qdrant server with tenant filters, GPU or hosted reranking, Batch API for
  backlog, rate-limit budgets per tenant, and the existing hash caches.

## 14. Known limitations and next steps

| Limitation | Next step |
|---|---|
| Evaluated on 14 synthetic questions only | A larger, harder set with coder-labelled answers |
| The reranker lowered MRR in the ablation and costs most latency and memory | Evaluate answers in `hybrid` mode; drop it if they hold |
| Uncited sentences in the answer text are not verified | Return the answer as cited sentences; entailment check |
| A matching quote does not prove it supports the claim | Entailment judge before display |
| PHI in retrieved text reaches the model; OCR sends images first | De-identify context; local OCR or BAA endpoint |
| The small NER model misses some names | A clinical de-identification model |
| Complex questions take about 40 s | Fewer agent steps, no or smaller reranker, GPU |
| Confidence is heuristic | Calibrate against reviewer decisions |
| One worker, in-memory sessions and checkpoints, shared role codes | Qdrant server, shared session store, SSO |
| Mock reference tables | Licensed code sets and real policy rules |

## 15. Productionising inside RAAPID

In short: a model endpoint under a BAA in a private network; containers for API and workers; queue-based ingestion;
a server or managed vector index; single sign-on, role-based access and tenant isolation; a secrets manager;
encryption and retention; PHI-safe logs, tracing and audit; versioned prompts, models and indexes with the evaluation
gate in CI; a coder review queue whose decisions become the labelled set; a shadow pilot before any suggestion
affects a submission. The Azure version of this follows. **Nothing has been built or priced on Azure.** Items marked
**verify** need checking against Microsoft's documentation.

### Azure target architecture (proposed, not built)

#### 15.1 Service mapping

| Today | On Azure | Notes |
|---|---|---|
| FastAPI process | Azure Container Apps (API) | AKS if the platform team already runs it |
| Next.js on a laptop | Container Apps or App Service | Behind Azure Front Door with WAF |
| Cloudflare tunnel | Front Door plus API Management | Throttling, quotas, token validation |
| Gemini chat and light models | Azure OpenAI models in Microsoft Foundry | See 15.2 |
| `gemini-embedding-001` | Azure OpenAI embeddings | Requires re-embedding the whole corpus |
| Gemini vision OCR | Azure Document Intelligence (Read and Layout) | Detects handwriting; **verify** accuracy and languages on our documents |
| Figure captioning | A multimodal Azure OpenAI model | Same skill file |
| Embedded Qdrant | Azure AI Search | See 15.3 |
| Local reranker | AI Search semantic ranker | Compare by ablation first |
| SQLite tables | Azure SQL Database or PostgreSQL Flexible Server | Read-only user, one schema per tenant |
| Uploads and images on disk | Azure Blob Storage | Private, with lifecycle rules |
| In-process ingestion | Service Bus plus Container Apps jobs | Retries, dead-letter queue |
| In-memory sessions and checkpoints | Azure Managed Redis; PostgreSQL checkpointer | Needed for more than one replica |
| Document registry JSON | PostgreSQL or Cosmos DB | |
| In-process MCP server | Its own Container App behind API Management | Entra ID authentication |
| Shared access codes | Microsoft Entra ID app roles | See 15.4 |
| `.env` secret | Managed identity plus Key Vault | Prefer no keys at all |
| Presidio | Presidio in the VNet, or Azure AI Language PII detection (**verify** health-data coverage) | |
| Prompt-injection rules | Add Azure AI Content Safety Prompt Shields (**verify**) | Defence in depth |
| JSON logs | Application Insights and Azure Monitor | OpenTelemetry traces |
| Manual evaluation | CI/CD in GitHub Actions or Azure DevOps with an evaluation gate | |

#### 15.2 Model choice on Azure

- Gemini was not found in the Microsoft Foundry catalog. Options: (a) **move to Azure OpenAI models** (recommended
  for PHI: Foundry Models sold by Azure are listed under Microsoft's product terms for HIPAA; **verify** in the
  Service Trust Portal); (b) keep Gemini on Google Vertex AI as a cross-cloud call, which adds a second vendor,
  agreement and network path; (c) Claude in Foundry exists, but its HIPAA scope there could not be confirmed
  (**verify** before any PHI use).
- A BAA alone does not make a solution compliant.
- Any model change must pass the evaluation set again. Prompts, token budgets, structured output and the thought
  stream may all need adjustment.

#### 15.3 Vector database on Azure

| Option | For | Against |
|---|---|---|
| **Azure AI Search (recommended)** | Managed hybrid search with semantic ranker, filters, private endpoints, document-level trimming | Cost per tier; less control over fusion and rerank |
| Qdrant on AKS or managed Qdrant | Smallest code change | We operate it, or add a vendor |
| PostgreSQL with pgvector | One database for metadata, tables and vectors | Hybrid ranking and scale need more work |
| Cosmos DB vector search | Good if data already lives in Cosmos | Retrieval features need evaluation |

Proposed index fields: `chunk_id`, `doc_id`, `doc_name`, `page`, `sheet`, `section`, `modality`, `text`
(searchable), `vector`, `image_url`, `ocr_confidence`, `phi_entity_types`, `tenant_id`, `allowed_groups`,
`content_hash`, `ingested_at`, `index_version`. Use blue/green indexes behind an alias for re-embedding.

#### 15.4 RBAC on Azure

1. Users sign in with Entra ID (OpenID Connect). The web app gets an access token for the API.
2. App roles: `Viewer` (ask), `Editor` (upload), `Admin` (delete, manage), `Coder` (accept or reject codes),
   `Auditor` (read audit logs). Assign them to Entra groups.
3. API Management validates the token; the API checks the role per endpoint. The existing `require(permission)`
   dependency is the single place to change.
4. **Document-level access:** store `tenant_id` and `allowed_groups` on every chunk and filter every search by the
   caller's claims, on the server. Azure AI Search also offers Entra-based document-level enforcement; sources
   disagree on whether it is generally available, so **verify** before relying on it.
5. **Tools:** the MCP server receives the caller's identity and applies the same filters, including to SQL
   (separate schemas, read-only users, row-level security). The model never chooses the tenant or the filter.
6. Service-to-service: managed identities with least-privilege Azure roles. Privileged access through PIM.
7. Audit: who asked what, which documents were read, which codes were accepted, without storing PHI in logs.

#### 15.5 Target diagram

```mermaid
flowchart TB
  U[Users] --> FD[Front Door + WAF] --> WEB[Web app]
  U -. sign in .-> ID[Entra ID]
  WEB --> APIM[API Management] --> API[API and agent: Container Apps]
  API --> AOAI[Azure OpenAI in Foundry]
  API --> MCP[MCP tool server: Container Apps]
  MCP --> SRCH[(Azure AI Search)]
  MCP --> SQL[(Azure SQL / PostgreSQL)]
  API --> STATE[(Redis / PostgreSQL: sessions, checkpoints, reviews)]
  API --> BLOB[(Blob Storage)]
  BLOB --> BUS[Service Bus] --> JOBS[Ingestion jobs]
  JOBS --> DI[Document Intelligence]
  JOBS --> AOAI
  JOBS --> SRCH
  JOBS --> SQL
  API --> MON[Application Insights]
  API --> KV[Key Vault / managed identity]
```

All data services sit behind private endpoints in a virtual network.

#### 15.6 Code changes needed

| Module | Change |
|---|---|
| `app/llm/gemini.py` | Replace with an Azure OpenAI client; keep retries, rate limits, cost accounting |
| `app/indexing/embeddings.py`, `qdrant_store.py`, `app/retrieval/` | Azure AI Search adapter; add security filters |
| `app/ingestion/ocr.py`, `vision.py` | Document Intelligence and multimodal captions |
| `app/ingestion/pipeline.py` | Queue-driven, stateless workers; Blob storage |
| `app/tables/store.py` | Azure SQL or PostgreSQL; database permissions replace the SQLite authorizer |
| `app/tools/server.py`, `client.py` | Standalone MCP service over streamable HTTP with identity passthrough |
| `app/memory/`, `app/agent/graph.py` | Durable sessions and checkpoints |
| `app/api/access.py` | Entra token validation and app roles |
| `app/services.py` | The single composition root, where adapters are swapped in |

### Production practices

- **Security and compliance:** BAA and data-residency review; private networking; encryption (customer-managed
  keys if required); retention and deletion; de-identification of retrieved context; security review and
  penetration test.
- **Reliability:** several replicas, health probes, circuit breakers, provisioned or reserved model capacity where
  justified, backups, a recovery plan with agreed targets.
- **Scale and latency:** move reranking off the API CPU; cache embeddings and OCR by hash; Batch processing for
  backlogs; fewer search steps per question; route easy work to smaller models after evaluation.
- **Quality:** a larger adjudicated gold set; sentence-level support checks; calibrated thresholds and confidence;
  coder accept/reject queue that becomes labelled data.
- **Operations:** infrastructure as code (Bicep or Terraform); dev, test and production; CI gate on tests and
  evaluation; blue/green with rollback of image, prompts, model deployment and index together.
- **Monitoring:** latency, errors, refusal rate, review rate, tool failures, tokens and cost per tenant, drift.
- **Cost:** estimate with the Azure pricing calculator for the chosen region and tiers. No Azure cost has been
  estimated yet.

### Roadmap (proposed; durations are rough assumptions, not commitments)

| Phase | Content | Exit criterion |
|---|---|---|
| 0. Fix and measure (1-2 weeks) | v2 against v3, reranker decision, larger question set | A chosen baseline |
| 1. Azure foundation (2-3 weeks) | IaC, network, Entra ID, Key Vault, monitoring, containers | Synthetic demo on Azure |
| 2. Service swap (3-4 weeks) | Azure OpenAI, AI Search, Document Intelligence, SQL, queue | Evaluation at least equal to baseline |
| 3. Hardening (3-4 weeks) | Document-level access, review queue, audit, load and security tests | Security and compliance sign-off |
| 4. Shadow pilot | Suggestions compared with coders, no effect on submissions | Agreed precision, recall and unsupported-code rate |

### References for the Azure sections

- [Entra-based document-level security in Azure AI Search (announcement)](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/announcing-enterprise-grade-microsoft-entra-based-document-level-security-in-azu/4418584)
- [Azure AI Search features](https://docs.azure.cn/en-us/search/search-features-list)
- [Claude in Microsoft Foundry](https://platform.claude.com/docs/en/build-with-claude/claude-in-microsoft-foundry)
- [Microsoft Foundry Models field guide](https://techcommunity.microsoft.com/blog/microsoftmissioncriticalblog/microsoft-foundry-models-a-field-guide-for-cloud-solution-architects/4541912)
- [Document Intelligence Read model](https://learn.microsoft.com/azure/ai-services/document-intelligence/concept-read)
- [MCP authentication on Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/mcp-authentication)
- [Securing MCP servers with API Management](https://learn.microsoft.com/azure/api-management/secure-mcp-servers)
- [HIPAA BAA and Foundry Models (Microsoft Q&A)](https://learn.microsoft.com/en-us/answers/questions/5941618/is-default-abuse-monitoring-for-azure-openai-found)

## 16. Assignment coverage

Checked against the RAAPID take-home assignment PDF. **Built** = implemented and tested. **Pending** = needs a person.

### Task 1

| Assignment asks | Where | Status |
|---|---|---|
| Ingest 5-10 mock documents | 7 files in `sample_docs/`, [pipeline.py](app/ingestion/pipeline.py) | Built |
| Retrieve only relevant chunks | [retriever.py](app/retrieval/retriever.py) | Built |
| Answer strictly from context, inline citations | [answer.py](app/agent/nodes/answer.py), [validate.py](app/agent/validate.py) | Built (limit in section 14) |
| At least one real tool call in the loop | [MCP server](app/tools/server.py), [gather.py](app/agent/nodes/gather.py) | Built (5 model tools over MCP, 1 server-only fallback) |
| Schema-enforced, validated JSON | [answer.py](app/schemas/answer.py) | Built |
| Demonstrably restricted to the corpus | Forced search, verifier, refusal without generation | Built; E14 passed live |
| Chunking with reasoning; documents over context limits | Section 5, [chunking.py](app/ingestion/chunking.py) | Built |
| Validation with retry or repair | `validate` / `repair` nodes | Built |
| Prompt v1 to v2 with explanation | [docs/PROMPTS.md](docs/PROMPTS.md) | Built; measured: both 14/14, v2 stricter on E14. v3 added later |
| At least two failure modes handled | Section 11 | Built |
| 5-10 query eval set, scored, runnable | [golden_set.json](evals/golden_set.json), [run_deterministic.py](evals/run_deterministic.py) | Built; **core 10/10, all 14/14** |
| Refuses or flags unsupported answers | `refused`, `partial`, `needs_review` | Built |
| Confidence / missing-information signal | `confidence`, `missing_information`, `needs_human_review` | Built |
| Where a human stays in the loop, and why | Section 9 | Written |
| PHI/PII handling for real data | Section 9 | Written; local guard built |
| Synthetic data only | `sample_docs/`, [generate_samples.py](scripts/generate_samples.py) | Done |
| Prompt versions and reasoning logic | [docs/PROMPTS.md](docs/PROMPTS.md), section 7 | Done |
| Live end-to-end run including refusal | [demo_run.py](scripts/demo_run.py) | Done: [docs/DEMO_TRANSCRIPT.md](docs/DEMO_TRANSCRIPT.md) |
| Token cost, latency, scale note | Section 13, architecture note | Written, with live figures |
| 5-10 minute video or live demo | [docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md) | **Pending (to be recorded)** |
| Code repository | this repository, `make package` | Done |
| 1-2 page note | [docs/ARCHITECTURE_NOTE.md](docs/ARCHITECTURE_NOTE.md) and PDF | Done (2 pages) |

### Task 2

| Question | Where | Status |
|---|---|---|
| Debug it; RAG vs long context vs fine-tuning; cost and latency; failure-mode audit; evaluation approach; deployment call | [RAAPID_AI_TASK2.md](RAAPID_AI_TASK2.md) and PDF | Written (2 pages); latency for the hypothetical summary workflow is a stated assumption |

### Submission

Code, architecture note, Task 2 answers and evaluation results: ready. Video link: pending.

## 17. Tech choices, with what was rejected

| Concern | Chosen | Rejected, and why |
|---|---|---|
| Runtime | Python 3.12, uv | pip or Poetry: slower or heavier |
| API | FastAPI, one worker | Flask, Django |
| Agent | LangGraph | AgentExecutor (weaker human-in-the-loop), CrewAI/AutoGen (overkill), LlamaIndex |
| Model | Gemini Flash and Flash-Lite | A second provider (another key); local models (weak OCR) |
| OCR | Gemini vision | Tesseract (handwriting); torch-based OCR (heavy); cloud OCR services |
| Parsing | PyMuPDF, python-docx, openpyxl, python-pptx | Docling, Unstructured (heavy installs) |
| Embeddings | Gemini dense plus local BM25 | Local dense only (weaker); SPLADE (large) |
| Vector store | Embedded Qdrant | pgvector (account), Chroma (no native sparse), FAISS (no filtering) |
| Fusion | RRF in Python | Server-side fusion (less transparent in local mode) |
| Reranker | Local cross-encoder | Hosted rerank APIs (extra key); larger model (slow) |
| PHI | Presidio, local | Asking the LLM (sends PHI out); regex only |
| Memory | In-process with TTL | Database or Redis (persistence not wanted here) |
| Evaluation | Deterministic gate, RAGAS, own G-Eval | DeepEval library: not needed for one metric, and disk was tight |
| UI | Next.js, Tailwind, shadcn/ui | Streamlit. The spec had rejected full shadcn/ui; it was adopted at the project owner's request |

## 18. Glossary

- **MEAT:** Monitor, Evaluate, Assess, Treat: evidence that a condition was addressed at an encounter.
- **HCC:** Hierarchical Condition Category, the grouping used for risk adjustment. **V24 / V28:** CMS model versions.
- **RADV:** Risk Adjustment Data Validation, the CMS audit of submitted diagnoses.
- **BM25:** keyword ranking by term frequency and rarity. **RRF:** merging rankings by reciprocal rank.
- **Cross-encoder:** a model that scores a query and passage together.
- **hit@6 / MRR:** whether a right document is in the top 6 / how high the first one ranks.
- **RAGAS:** context recall (needed facts retrieved), context precision (retrieved text useful), answer relevancy,
  faithfulness (claims supported by context), answer and factual correctness (against the reference).
- **G-Eval:** an LLM judge that follows written evaluation steps before scoring.
- **BAA:** Business Associate Agreement, required before a vendor processes PHI.

## 19. Interview talking points

1. The model proposes; code decides: citations, quotes and code provenance are checked before anything is shown.
2. The first step always searches, so the model cannot skip retrieval.
3. The model never writes metadata; the server assembles citations, confidence and review flags.
4. Refusal is a first-class result with a list of what is missing.
5. Hybrid search because clinical text mixes meaning with exact tokens such as codes and MRNs.
6. Every suggested code needs a coder: suggestion, not coding.
7. PHI review is local and happens before the model call; its two gaps are stated openly.
8. Testing found real bugs: an unreadable citation marker slipped past the verifier, and the UI crashed on current browsers.
9. The custom G-Eval metric targets exactly what the code verifier cannot see.
10. Before real data: BAA endpoint, access control, audit trail, live evaluation gate, shadow pilot.

## 20. Build log: what was done, in order, and why

| Phase | What was done | Why |
|---|---|---|
| P0 Scaffold | Config, JSON logging, health endpoint, Gemini gateway, 7 synthetic documents, 14-item golden set | Fix the contract and the definition of "correct" before building |
| P1 Ingestion and retrieval | Loaders, chunking, Qdrant store, RRF, reranker | Evidence quality limits everything downstream |
| P2 Agent | Graph, four tools, structured output, verifier, repair, refusal, confidence, `/api/query` | The core assignment |
| P3 Deterministic evaluation | Golden-set runner and checks | A pass/fail gate; passed live after the fixes below |
| P4 Multimodal | OCR, captions, XLSX, PPTX | Matches the real document mix |
| P5 PHI and sessions | Presidio guard with interrupt/resume, memory, chat API | Human in the loop and follow-ups |
| P6 UI | Next.js app on shadcn/ui: uploads, status, cited chat, drawer, images, PHI dialog | A reviewer can check evidence |
| P7 Evaluation | RAGAS, ablation, custom G-Eval, live tests | Measure more than pass/fail |
| P8 Delivery | Documents, PDFs, demo and packaging scripts | Submission |

P1 to P5 were committed together, so the history has fewer commits than phases, and no `v-core` tag was made:
the core evaluation first passed live after all phases were built.

**Problems found and fixed**

| Problem | Fix |
|---|---|
| Every request returned 500 with `opentelemetry-api` 1.46 | Constrained below 1.46 |
| Git treated sample PDFs as text | `.gitattributes` marks binaries |
| `.gitignore` would have hidden `app/tools/data` and `web/lib` | Rules narrowed |
| Reranker returns raw logits | Sigmoid before the threshold |
| 8 s tool timeout too short for CPU reranking | `SEARCH_TIMEOUT_S=60` and start-up warm-up |
| Code `N18.4` detected as a person name | Names containing digits discarded |
| Names missed by the small NER model | Cue-based recognisers |
| Document section paths could break prompt delimiters | Escaped |
| Control characters in a PHI regex after a shell edit | Restored and source scanned |
| `[C7-C9]` style markers escaped validation | Unreadable markers are now errors, with tests |
| UI crashed on the first question in current Edge/Chrome (`scrollIntoView` returns a promise) | Effect body braced; verified in the browser |

| First live run: two required tools skipped | Six steps and server-forced tools |
| Parallel searches: "client has been closed" | One Gemini client behind a lock |
| Network outage shown as an internal error | Retried and reported as 503 |
| Search slow | Rerank 10 candidates instead of 20 |
| Users saw only "searching" for up to a minute | Live steps and reasoning stream; verified answer types in |
| RAGAS relevancy errors and empty factual correctness | Runner fixed and re-run |

**Added on request after the first live run:** streaming view, role-based access, general-knowledge fallback,
tunnel sharing (`scripts/share.py`, tested). Cloud Run files were also written, never run, and later removed.

**Then:** the general-knowledge fallback is recorded as its own tool call, `general_knowledge` (status and latency, also
when it fails), and marked amber in the UI. Offline tests: 141 passed. One live refusal (E09, metformin) showed it
after the document searches.

**Then (on request):** tools moved behind an MCP server; prompts became `SKILL.md` files with a new v3 answer
skill; CSV upload and the text-to-SQL tool were added. Two things only the live runs showed: the model skipped
`icd10_lookup` when a note already printed the codes, and it never chose `query_tables`, averaging search snippets
itself. Both tools are now required by the server for the questions that need them. Unused files were removed: the
old `app/prompts/` folder and the never-run Cloud Run deployment files.

**Final run:** 184 offline and 6 live tests pass; deterministic 14/14; G-Eval 13/14; RAGAS and latency in section 12.

**Then:** HNSW settings for Qdrant server mode, verified on a local server; this file and `RAAPID_AI_TASK2.md`
replaced `PROJECT_KNOWLEDGE.md` and `docs/TASK2_ANSWERS.md`; the progress checklist and two superseded evaluation
reports were removed.

**Latest:** searches restricted to one file no longer come back empty (section 23.5); `make purge` now also removes uploads, SQL
tables and a server collection; `make share` saves the latest
link and codes to `local/live_link.txt`; section 23 added.

## 21. File reference

| Path | Contents |
|---|---|
| `app/main.py`, `services.py`, `config.py`, `logging.py`, `cli.py` | App factory, object wiring, settings, PHI-safe logs, CLI |
| `app/llm/gemini.py` | Only path to Gemini: retries, concurrency, tokens, cost |
| `app/api/` | `health`, `me`, `documents`, `query`, `chat`, shared dependencies; `access` holds roles and the question limit; `stream` sends live steps, then the verified result |
| `app/llm/progress.py` | Pipeline steps and model thought summaries for the live view (never logged) |
| `app/schemas/` | Answer, API and ingestion contracts |
| `app/ingestion/loaders/` | One loader per format, type sniffing and upload limits |
| `app/ingestion/` (`elements`, `ocr`, `images`, `vision`, `chunking`, `pipeline`) | Element model, OCR, captions, cache, chunking, job pipeline |
| `app/indexing/` | Embedders and the Qdrant store |
| `app/retrieval/` | RRF, reranker, hybrid retriever |
| `app/agent/` (`graph`, `state`, `deps`, `validate`, `confidence`, `nodes/`) | The graph, verifier, scoring, nodes (`general` is the optional fallback) |
| `app/tools/` | MCP server (`server.py`), MCP client (`client.py`), one file per tool, shared timeout and records (`base.py`), mock data |
| `app/guardrails/phi.py` | PHI detection and redaction |
| `app/memory/session_store.py` | Sessions, window, summary, expiry |
| `app/tables/` | Spreadsheet reader, SQLite store with the read-only guard, text-to-SQL agents |
| `app/skills/` | Every prompt as a versioned `SKILL.md`, including the G-Eval judge |
| `evals/` | Golden set, shared checks, deterministic, RAGAS, G-Eval and ablation runners |
| `tests/` | Offline tests with fakes; `test_live.py` for the real API |
| `scripts/` | Samples, model check and warm-up, web setup, dev launcher, purge, demo, PDF export, packaging |
| `web/app`, `web/components`, `web/lib` | Page and theme; message card, dialogs, document panel; API client and session; `Activity.tsx` shows the live steps and reasoning, `useReveal.ts` types out the verified answer. `components/ui` is generated by shadcn |
| `docs/` | Architecture note, Task 2, prompts, evaluation report, demo transcript, video script, PDFs |
| `sample_docs/` | 7 synthetic documents: CHF/COPD discharge (with scanned page), handwritten note, coding guideline, diabetes/CKD note, CGM policy, lab workbook, training deck |
| `project.md`, `CLAUDE.md`, `README.md` | Specification, working rules, entry point |
| `RAAPID_AI.md`, `RAAPID_AI_TASK2.md` | This file; the Task 2 answers |

## 22. Differences from the specification

| Difference | Reason |
|---|---|
| Spec file is `project.md` | Its name in this repository |
| Extra settings `MODEL_CACHE_DIR`, `SEARCH_TIMEOUT_S` | Large model files; slow CPU reranking |
| `opentelemetry-api<1.46` | Incompatibility with the FastAPI version used |
| Health may report `unreachable`; extra `/api/session/{id}/end` | Clearer diagnosis; `sendBeacon` only sends POST |
| `/api/query` turns `review` into automatic redaction | A stateless call cannot pause |
| DOB needs a birth cue; labelled MRN needs a digit; cued-name recognisers | Fewer false positives and misses |
| Graph nodes grouped in three files; added `services.py`, `agent/deps.py`, `ingestion/vision.py`, `tools/base.py`, `schemas/ingestion.py` | Less boilerplate, clearer wiring |
| shadcn/ui, streaming view, roles, general-knowledge fallback, public sharing | Requested by the project owner |
| Added `run_geval.py`, `test_validate.py`, `test_geval.py`, `test_package.py` | Requested metric; regressions covered |

**Build machine note.** Windows 11 with a nearly full system drive: the virtualenv, caches, data and a portable
Node 22 live on `D:`. A fresh clone needs none of this.

## 23. Implementation reference, end to end

Sections 4 to 11 give the design and its reasons. This section gives the mechanics, as implemented in the code.

### 23.1 Ingestion, step by step

| Step | What happens | Code |
|---|---|---|
| 1. Upload | `POST /api/documents`, at most 20 files; each read up to the size limit plus one byte | [documents.py](app/api/documents.py) |
| 2. Validate | Type detected from the bytes; size (25 MB), page or slide (60) and archive-expansion limits; file name sanitised | [loaders](app/ingestion/loaders/) |
| 3. Register | SHA-256 of the content; `doc_id` is its first 16 characters. A file already `ready` is not processed again | [pipeline.py](app/ingestion/pipeline.py) |
| 4. Background job | Returns 202 at once. A lock processes one document at a time, to stay within model rate limits | `pipeline.process` |
| 5. `extracting` | The format's loader produces typed elements: heading, text, table, plus images and pages needing OCR | one loader per format |
| 6. `ocr` | Pages rendered at 200 DPI and transcribed by Gemini vision (skill `transcribe-page`): markdown, illegible-word count, handwriting flag, confidence | [ocr.py](app/ingestion/ocr.py) |
| 7. `captioning` | Images converted to PNG, small ones dropped, duplicates removed by hash, saved, then described (skill `describe-figure`) as summary, figure type, visible text, key values | [images.py](app/ingestion/images.py) |
| 8. `chunking` | Elements ordered by page and chunked (23.2) | [chunking.py](app/ingestion/chunking.py) |
| 9. `embedding` | Dense and sparse vectors; PHI entity types detected per chunk; old points of the document deleted, new ones written | [embeddings.py](app/indexing/embeddings.py) |
| 10. Spreadsheets | XLSX and CSV also loaded into SQLite for text-to-SQL | [tables](app/tables/) |
| 11. Done | `ready`, `ready_with_warnings` or `failed`, with counts, warnings and the time per stage | `DocumentRecord` |

**PDF specifics.** A line is a heading if its font is at least 1.12 times the body size and it is under 120
characters. Lines in the top or bottom 8% that repeat across pages are removed as headers and footers. Tables are
found with PyMuPDF and turned into markdown. A page goes to OCR if one image covers more than half of it, or it has
fewer than 80 characters of native text.

**XLSX specifics.** Each sheet is split into blocks; a block's first row is its header; rows are grouped 25 at a time
with the header repeated. Images are captioned, and native charts are described from the chart XML.

**Resilience.** OCR and caption calls run up to 4 at a time and are cached on disk by image hash. One failed page or
image becomes a warning. A job interrupted by a restart is marked failed with advice to upload again.

### 23.2 Chunking algorithm

1. **Group by structure.** Adjacent text with the same type, page, sheet and section path forms one group. Tables and
   images are never merged. Headings are not chunks; they live on in the section path.
2. **Small groups** (300 tokens or fewer) and images become one chunk.
3. **Tables** over 450 tokens are split by rows, repeating the header.
4. **Long text** is split into sentences. `bge-small-en-v1.5` embeds them; the distance between the two sentences
   before and the two after each position is measured; positions in the top 10% are breakpoints.
5. A new chunk starts at a breakpoint, or on reaching 300 tokens, once it holds at least 80. It never exceeds 450
   including overlap. A short tail joins the previous chunk if both fit.
6. **Overlap:** up to 60 tokens of whole sentences from the previous chunk of the same group.
7. **Two texts per chunk:** `display_text` (shown and quoted) and the embedded text, which adds the header
   `[document | section | page or slide]`.

This is a hybrid of structure-aware, semantic and size-bounded chunking with contextual headers. It was not compared
against plain fixed-size chunking.

### 23.3 Metadata stored with every chunk

| Field | Meaning | Used for |
|---|---|---|
| `doc_id`, `doc_name` | Content-hash ID and file name | Citations, deletion, **filtering by name** |
| `file_type` | pdf, docx, xlsx, csv, pptx, txt, md | Indexed; not exposed as a filter |
| `modality` | text, table, image, ocr, notes | Citations, **filtering by content type** |
| `page`, `sheet`, `section_path` | Where it came from | Citation location, contextual header |
| `chunk_index`, `content_hash` | Position and source | Stable point ID: UUID5 of hash and index |
| `token_count` | Size | Context budget |
| `display_text`, `text` | Shown text; embedded and reranked text | Quoting; search |
| `image_path` | Saved figure | Image shown with the answer |
| `ocr_confidence` | low, medium, high | Review flag when low text is cited |
| `phi_entities` | Entity **types** only, never values | Recorded; no filter or masking uses it yet |
| `ingested_at` | UTC time | Record keeping |

### 23.4 Vector database and index

- **Qdrant**, one collection (`clinical_docs`) with two named vectors per point: `dense` (768 dimensions, cosine) and
  `sparse` (BM25 term weights, with Qdrant's IDF modifier).
- **Two modes.** Embedded (a folder, exact search, one process) is the default. Server mode (`QDRANT_URL`) adds the
  **HNSW** graph (`m=16`, `ef_construct=100`, search `ef=128`, built above 10,000 KB of vectors) and keyword payload
  indexes on `doc_id`, `doc_name`, `modality`, `file_type`.
- IVF is not offered by Qdrant. At this corpus size the index choice does not change results (section 6).
- A change of embedding dimension is detected at start-up and asks for a purge and re-ingest.
- The document list is separate, in `registry.json`; spreadsheets are also in `tables.db`.

### 23.5 Retrieval pipeline and metadata filtering

`query -> dense top 30 + BM25 top 30 -> RRF (k=60) -> top 10 reranked -> drop below 0.05 -> at most 6 chunks, 6,000 tokens`

**Metadata filtering is implemented.** `search_documents` takes two optional arguments, `modality` and `doc_name`,
which become Qdrant `must` conditions applied inside both searches, before ranking. The model decides when to use
them; the skill tells it to leave them unset unless useful. In four evaluation runs before the fix below, 16 of 137
search calls used a filter: 15 on `doc_name`, 1 on `modality`.

**A bug found in those runs, and the fix.** 7 of the 15 searches restricted to one file returned nothing, although
the file held matches: vague wording scored below the rerank threshold. Now, if a `doc_name` filter is set and nothing
clears the threshold, the **three best passages of that file** are kept. The search never widens to other files.
Replayed on four of the failed queries, each now returns 3 passages. Their rerank scores are very low (under 0.05),
so they lower confidence, and the answer prompt and verifier still decide whether they support anything.

**Limits of the filtering.** File names must match exactly. There is no filter by page, date, file type or patient,
and no filter control in the UI or REST API. It is a relevance aid, **not** access control: per-user or per-tenant
filtering would have to be set by the server (section 15.4).

### 23.6 Models

| Task | Model | Where it runs |
|---|---|---|
| Tool choice and cited answer | `gemini-3.8-flash` | Gemini API |
| Follow-up rewrite, search rewrite, memory summary | `gemini-3.5-flash-lite` | Gemini API |
| OCR; figure captions | `gemini-3.8-flash`; `gemini-3.5-flash-lite` | Gemini API |
| Dense embeddings | `gemini-embedding-001`, 768 dimensions, separate document and query task types, batches of 50 | Gemini API |
| Sparse vectors | `Qdrant/bm25` (FastEmbed) | Local |
| Chunk breakpoints | `BAAI/bge-small-en-v1.5` | Local |
| Reranker | `BAAI/bge-reranker-base` cross-encoder, sigmoid scores | Local, CPU |
| PHI detection | Presidio with spaCy `en_core_web_sm` and custom patterns | Local |

Temperature is set to 0; `gemini-3.8-flash` reports that it uses fixed sampling and ignores the setting.

### 23.7 How a model request is assembled

- **Evidence gathering:** system message is the `gather-evidence` skill; the user message is the standalone question.
  Tools are bound through native function calling. Tool results go back wrapped in `<tool_data>`.
- **Answer:** system message is the `answer-v3` skill. The user message has, in order: the conversation so far (marked
  as not evidence), the question, its standalone form, `CONTEXT` with one `<document id source location type>` block
  per chunk, and `TOOL RESULTS`. Document text is escaped so it cannot close its own block.
- **Structured output:** the `LLMDraft` JSON schema is enforced by the API, then checked again by code.
- **Repair:** the same messages, plus the rejected reply and the list of errors (skill `repair-answer`).

The full skill and technique table is in section 7.

### 23.8 How data is shown

| Part of the screen | Content |
|---|---|
| Sidebar | New and end session, signed-in role, upload area (by permission), documents with status, chunk count and warnings; polled every 1.5 s while processing |
| While answering | Pipeline steps, elapsed seconds and the model's thought summaries, labelled as unchecked |
| Answer card | Status, confidence level and score, human-review badge, tools used, the answer with clickable citation chips, refusal reason |
| Extras | Cited figures as thumbnails; suggested codes with their evidence; the separate unverified general-knowledge box |
| Details | Missing information, review and confidence reasons, each tool call with status and latency, PHI action, total time, tokens, cost, trace ID |
| Citation drawer | File, page, sheet or slide, section, content type, the snippet (up to 700 characters) and image |
| PHI dialog | Entity types and a redacted preview; redact, send as is, or cancel. Closing it cancels |

Links and images inside model text are not rendered. The verified answer is revealed progressively in about 2 seconds.

### 23.9 Where data lives

| Data | Location | Removed by |
|---|---|---|
| Uploaded files | `DATA_DIR/uploads/<doc_id>/` | Document delete, `make purge` |
| Extracted images | `DATA_DIR/media/<doc_id>/` | Document delete, `make purge` |
| Vectors and chunk metadata | Embedded Qdrant folder, or the Qdrant server | Document delete, `make purge` |
| Document registry | `DATA_DIR/registry.json` | Document delete, `make purge` |
| Spreadsheet tables | `DATA_DIR/tables.db` | Document delete, `make purge` |
| OCR and caption cache | `DATA_DIR/cache/` | `make purge` |
| Sessions and paused reviews | Process memory only | End session, expiry, restart |
| Latest public link and codes | `local/live_link.txt` (ignored by Git and the zip; holds secrets) | Overwritten by `make share` |
| API key and settings | The root `.env` | by hand |

Deleting a document does not remove its cached OCR and caption text; `make purge` does. There is no backup,
versioning or encryption at rest.

### 23.10 Latency management

**In place**

- Local models are loaded at start-up, so the first question does not pay for it.
- Independent tool calls are requested together and run concurrently; blocking retrieval runs in worker threads.
- Reranking is limited to 10 candidates (cut from 20 after measuring).
- At most 6 agent steps and 2 repairs; light model for rewrites and summaries.
- Limits: search 60 s, text-to-SQL 90 s, other tools 8 s, one model call 60 s, web proxy 180 s.
- At most 4 concurrent asynchronous Gemini calls; 3 attempts with exponential backoff on 429, 5xx and network errors.
- Streaming of steps and thoughts, with a ping every 10 s; if the browser leaves, the turn is cancelled.
- OCR and captions cached by image hash; unchanged files skipped.

**Measured.** One live request through the public link on 2026-12-06 took 24.4 s: answer generation 9.5 s, agent
decisions 8.1 s, tools 6.7 s, PHI check 8 ms, verification under 1 ms. Evaluation p50 and p95 are in section 12.
Every response reports its own per-step times in `meta.latency_ms`.

**Not done:** no answer or query-embedding cache; dense and sparse searches run one after the other; one CPU reranker
inference at a time, so concurrent users queue; no load test; no latency target or alerting.

### 23.11 Session management

1. The browser calls `POST /api/session` on the first question and keeps the random ID in `sessionStorage`.
2. Each turn sends the ID. The server passes the last 6 turns and the rolling summary into the graph.
3. A follow-up is rewritten as a standalone question before searching.
4. After a finished turn the question (redacted if chosen), answer and cited file names are stored. Cancelled turns
   are not.
5. A seventh turn pushes the oldest into a summary of at most 250 tokens.
6. A PHI pause keeps a checkpoint under `session:turn`. Resume claims it once; a new message discards it; a second
   decision gets 409.
7. The session ends on "End session", on leaving the page (`sendBeacon`), or after 60 idle minutes (swept every
   minute). An unknown or expired ID gets 404, and the UI starts a fresh session once.

Sessions are not tied to a person or a role code, live in one process and are lost on restart.

### 23.12 Access, limits and logs

- Roles: viewer (ask), editor (also upload), admin (also delete), from three codes, compared in constant time.
  Health is the only open API path; `/mcp` needs the admin code.
- `RATE_LIMIT_PER_HOUR` counts questions for the whole process, not per user; the share script sets 60.
- Logs are JSON with a trace ID returned in `x-trace-id`. Fields that could carry content, and exception messages,
  are dropped unless `LOG_CONTENT=true`.

### 23.13 Main settings

All are in [config.py](app/config.py) and [.env.example](.env.example).

| Area | Settings and defaults |
|---|---|
| Chunking | `CHUNK_TARGET_TOKENS=300`, `MIN=80`, `MAX=450`, `OVERLAP=60`, `SEMANTIC_BREAKPOINT_PCTL=90`, `XLSX_ROWS_PER_CHUNK=25` |
| Retrieval | `RETRIEVE_K_EACH=30`, `RRF_K=60`, `RERANK_CANDIDATES=10`, `FINAL_K=6`, `RERANK_MIN_SCORE=0.05`, `CONTEXT_TOKEN_BUDGET=6000` |
| Index | `QDRANT_URL` blank, `QDRANT_HNSW_M=16`, `EF_CONSTRUCT=100`, `EF_SEARCH=128`, `THRESHOLD_KB=10000` |
| Agent | `PROMPT_VERSION=v3`, `MAX_TOOL_ITERATIONS=6`, `MAX_REPAIR_ATTEMPTS=2`, `SHOW_THINKING=true`, `GENERAL_FALLBACK=false` |
| Memory | `MEMORY_WINDOW_TURNS=6`, `MEMORY_SUMMARY_MAX_TOKENS=250`, `SESSION_TTL_MINUTES=60` |
| Guardrails | `PHI_POLICY=review`, `PHI_SCORE_THRESHOLD=0.6`, `LOG_CONTENT=false` |
