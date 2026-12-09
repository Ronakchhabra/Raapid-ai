# RAAPID Grounded Clinical RAG

A question-answering service for clinical and payer-policy documents. You upload documents, ask a question, and get
an answer that **cites the exact passages it came from**, or a clear refusal when the documents do not contain the
answer. Every answer is checked by code before it is shown, and a person is asked before any possible patient
information leaves the machine.

> **Synthetic data only.** All names, MRNs, clinics, payers, policies and risk coefficients in this repository are
> invented. Do not upload real patient data: this build uses the public Gemini API, which is not covered by a
> healthcare data agreement.

**Stack:** FastAPI, LangGraph, Gemini, Qdrant, MCP tools, Next.js with shadcn/ui, RAGAS and a custom G-Eval metric.

## Live demo

| | |
|---|---|
| **Link** | hhttps://opinion-livestock-employment-scripts.trycloudflare.com |
| **Access code** | 
- Viewer: 2Dwu4Yq638wITvp2 
- Editor: hR9NsJhhDUoZ1iod
- Admin: 5sCR3Fx0-woxo4nP |

Open the link, enter the code, and try one of the example questions on the first screen. The demo runs on the
author's own computer through a temporary tunnel, so it works only while that computer is switched on and the link
is running. The address changes each time it is restarted; if it does not open, ask for the current one. It holds
the seven synthetic sample documents plus one assignment PDF, and each question costs a little model quota, so it
allows 60 questions an hour. Uploading and deleting need a higher role and are not available with this code.

## Contents

1. [What it does](#what-it-does)
2. [How a question is answered](#how-a-question-is-answered)
3. [Quick start](#quick-start)
4. [Using it](#using-it)
5. [How it works](#how-it-works)
6. [Safety and privacy](#safety-and-privacy)
7. [Configuration](#configuration)
8. [Testing and evaluation](#testing-and-evaluation)
9. [Measured results](#measured-results)
10. [Share a temporary public link](#share-a-temporary-public-link)
11. [Project layout](#project-layout)
12. [Known limitations](#known-limitations)

## What it does

| Capability | Detail |
|---|---|
| **Reads mixed documents** | PDF, DOCX, XLSX, CSV, PPTX, TXT and Markdown: text, tables, figures, speaker notes, and **scanned or handwritten pages** (read with Gemini vision) |
| **Retrieves only what is relevant** | Hybrid search (meaning plus exact keywords), fused and re-ranked, with a relevance cut-off and a token budget |
| **Answers strictly from the documents** | Structured JSON with inline citations `[C1]`; every claim carries a quote that code checks against the cited passage |
| **Refuses honestly** | Out-of-corpus or unsupported questions return `refused` with a list of what is missing, without generating an answer |
| **Calls tools** | ICD-10 code lookup, a mock risk-score calculator, a coverage-criteria checker, and text-to-SQL over uploaded spreadsheets, all served over MCP |
| **Keeps a human in the loop** | Possible patient information in a question pauses for a decision; suggested diagnosis codes are flagged for a certified coder |
| **Remembers the conversation** | Follow-up questions work, using a sliding window plus a rolling summary |
| **Shows its work** | Live steps and model reasoning while it works, a confidence score, review flags, tool calls, latency, tokens and cost for every answer |

## How a question is answered

```mermaid
flowchart LR
  Q[Question] --> P[PHI check]
  P --> C[Make follow-ups standalone]
  C --> A[Agent: choose tools]
  A <--> T[MCP tools: search, ICD-10, SQL, coverage, risk]
  A --> G{Evidence found?}
  G -- no --> R[Rewrite search once] --> A
  G -- still none --> X[Refuse with missing information]
  G -- yes --> W[Write answer as JSON]
  W --> V[Verify citations and quotes]
  V -- fails --> F[Repair, up to 2 times] --> V
  V -- passes --> S[Server builds citations, confidence, review flags]
```

1. **PHI check.** Presidio runs locally on the question. By default the user chooses to redact, send as is, or cancel.
2. **Contextualise.** A follow-up such as "and the discharge value?" becomes a standalone question.
3. **Gather evidence.** The agent always searches first, then may call other tools. A required tool (for example the
   coverage checker for an eligibility question) is forced by the server if the model skips it.
4. **Grade.** No evidence leads to one reworded search, then a refusal.
5. **Generate.** The model returns schema-enforced JSON: status, answer, claims with supporting quotes, suggested codes
   and missing information.
6. **Verify.** Code checks every citation label exists, every quote appears in the cited passage, and every suggested
   code came from the code-lookup tool. Failures go back to the model for repair; after two failed repairs the answer
   is marked `needs_review` and keeps only verified claims.
7. **Finalise.** The server, not the model, builds the citations, images, confidence score and review flags.

## Quick start

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 20.9 or newer, and a Gemini API key.

```bash
cp .env.example .env     # then paste your GEMINI_API_KEY into .env
make setup               # Python and web dependencies, local model files
make check-models        # confirms the configured model IDs exist for your key
make dev                 # API on :8000, web UI on http://localhost:3000
```

The seven sample documents in `sample_docs/` are indexed automatically on the first start. Try:

> *Does the endocrinology patient meet the Northwind CGM coverage criteria? Cite the criteria.*

On Windows, use `mingw32-make` instead of `make`, or run the commands listed inside the `Makefile`.

| Command | What it does |
|---|---|
| `make dev` | Start the API and the web UI together |
| `make api` / `make web` | Start only one of them |
| `make ingest` | Index `sample_docs/` from the command line |
| `make test` | Offline tests, no API key needed |
| `make eval`, `make ragas`, `make geval`, `make ablation` | Live evaluations (see below) |
| `make demo` | Run a scripted end-to-end session, including a refusal |
| `make share` | Open a temporary public link |
| `make purge` | Delete uploaded files, vectors, SQL tables, images and caches |
| `make lint` | Ruff on the Python code |
| `make package` | Build `dist/raapid-clinical-rag.zip` and check it holds no secrets |

Stop the API before running evaluations, `ingest` or `purge`: embedded Qdrant allows one process at a time.

## Using it

**In the web UI**

- Upload documents in the left panel (editor or admin role). Each shows its stage and chunk count.
- Ask a question. Steps and the model's reasoning stream while it works; the verified answer appears after.
- Click a citation chip such as `C1` to open the source passage, file, page or sheet, and any image.
- Open **Details** on an answer for missing information, review reasons, confidence breakdown, each tool call with its
  latency, and tokens and cost.
- If a question contains possible patient information, a dialog offers **Redact and continue**, **Send as is** or
  **Cancel**. Closing it cancels.

**From a terminal**

```bash
uv run python -m app.cli ask "What was the BNP at admission and at discharge?"
uv run python -m app.cli ask "..." --retrieve-only     # show the ranked passages only
```

**Through the API**

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Key, model and vector store status (never the key itself) |
| `POST /api/documents`, `GET /api/documents`, `DELETE /api/documents/{id}` | Upload, list and status, delete |
| `POST /api/session`, `DELETE /api/session/{id}` | Start and end a conversation |
| `POST /api/chat`, `POST /api/chat/stream` | Ask within a session (the stream sends live steps, then the result) |
| `POST /api/chat/resume` | Answer a PHI review |
| `POST /api/query` | Stateless question; a PHI review becomes automatic redaction |
| `GET /api/me` | The caller's role and permissions |
| `GET /api/media/{doc}/{file}` | An extracted image used as evidence |

A minimal call:

```bash
curl -s localhost:8000/api/query -H "content-type: application/json" \
  -d '{"query": "What does the guideline require to support a diagnosis?"}'
```

The response is a `GroundedAnswer` (abridged; the values are illustrative):

```json
{
  "status": "answered",
  "answer": "… [C1]",
  "claims": [{"statement": "…", "citation_ids": ["C1"], "support_quote": "…"}],
  "citations": [{"id": "C1", "doc_name": "03_risk_adjustment_documentation_guideline.pdf", "page": 2, "snippet": "…"}],
  "tool_calls": [{"tool": "search_documents", "status": "ok", "latency_ms": 2391.4}],
  "suggested_codes": [],
  "confidence": {"score": 0.91, "level": "high", "reasons": ["…"]},
  "missing_information": [],
  "needs_human_review": false,
  "meta": {"latency_ms": {"total": 24440.4}, "tokens_in": 9334, "tokens_out": 1583, "est_cost_usd": 0.0129}
}
```

`status` is one of `answered`, `partial`, `refused`, `needs_review` or `cancelled`.

## How it works

### Ingestion

Upload → type check from the file bytes → size and page limits → SHA-256 of the content (a file already indexed is
not processed again) → extract → OCR → figure captions → chunk → embed → store. Progress is visible per document.

- **Scanned and handwritten pages.** A PDF page goes to Gemini vision if an image covers more than half of it or it
  has fewer than 80 characters of native text. Results are cached by image hash.
- **Figures.** Meaningful images are saved, described, searchable and shown with the answer when cited.
- **Spreadsheets** are indexed as text chunks, and also loaded into SQLite so numeric questions can be answered
  exactly (see the SQL tool).
- A failed page or image becomes a warning on the document; the rest still ingests.

### Chunking

Structure first (headings, tables and images stay whole), then **semantic breakpoints** inside long sections using a
local sentence-embedding model (`bge-small-en-v1.5`). Target 300 tokens, minimum 80, maximum 450, with up to 60
tokens of whole-sentence overlap that never crosses a section boundary. Oversized tables split by rows and repeat the
header. Each chunk is embedded with a header `[document | section | page]`; the displayed and quoted text does not
include it.

### Retrieval and metadata filtering

1. **Dense** search with `gemini-embedding-001` (768 dimensions) and **sparse** BM25 search (FastEmbed), 30 each.
2. **Reciprocal Rank Fusion** merges the two lists without needing comparable scores.
3. **Cross-encoder rerank** (`BAAI/bge-reranker-base`) of the top 10; scores below `0.05` are dropped.
4. At most 6 passages within 6,000 tokens go to the model.

Every chunk stores its document, file type, content type (`text`, `table`, `image`, `ocr`, `notes`), page or sheet,
section path, OCR confidence and the PHI **types** found (never the values). The search tool can filter by **file
name** and **content type**; when a search is limited to one named file, that file's three best passages are kept
even if they score under the cut-off.

### Vector store

Qdrant with two vectors per chunk (dense and sparse). **Embedded mode** (a local folder, exact search, one process)
is the default. Set `QDRANT_URL` to use a Qdrant server, which adds an **HNSW** index and keyword indexes on the
filter fields. On the sample corpus the HNSW results matched exact search on 140 of 140 top-10 neighbours.

### Tools (served over MCP)

All tools live in one MCP server ([app/tools/server.py](app/tools/server.py)). The agent discovers them over the
protocol; nothing is wrapped on the agent side.

| Tool | Purpose |
|---|---|
| `search_documents` | Hybrid retrieval, optional file and content-type filters |
| `icd10_lookup` | Code, prefix or term lookup in a 40-code mock table; suggested codes must come from here |
| `risk_score_calculator` | Combines mock risk coefficients, one per risk group |
| `check_coverage_criteria` | Judges a patient's facts against the mock CGM policy: met, not met or insufficient information |
| `query_tables` | **Text-to-SQL** over uploaded spreadsheets: a planner, a generator, a read-only executor, an error fixer and an answer writer. SQLite itself enforces read-only access, one statement, a time limit and a row limit |
| `general_knowledge` | Optional, off by default; unverified background shown apart from the answer after a refusal |

Every tool has a timeout and returns a structured error instead of raising. Set `MCP_HTTP=true` to also expose the
server at `/mcp` for other MCP clients (admin only, and such clients skip the agent's PHI checkpoint).

### Prompts are skills

Each prompt is a versioned `SKILL.md` in [app/skills/](app/skills/): YAML header (name, version, technique, allowed
tools) plus instructions.

| Skill | Technique |
|---|---|
| `gather-evidence` | Role, ReAct loop, ReWOO-style planning of independent calls, few-shot trajectories |
| `answer-v3` (default) | Role, rules, few-shot (answered, partial, refused), self-verification |
| `repair-answer` | Self-correction from validator feedback |
| `contextualize-question`, `rewrite-search` | Role and few-shot |
| `sql-planner`, `sql-generator`, `sql-fixer`, `sql-answer` | Plan-then-execute, few-shot, self-correction from database errors |
| `judge-audit-readiness` | G-Eval: fixed chain-of-thought evaluation steps |
| `transcribe-page`, `describe-figure`, `summarize-memory`, `general-knowledge` | Rules and structured output |
| `answer-v1`, `answer-v2` | Kept for comparison: zero-shot baseline, then rules without examples |

Choose the answer prompt with `PROMPT_VERSION=v1|v2|v3`.

### Sessions

The browser keeps a random session ID. The server keeps the last 6 turns and a rolling summary of at most 250 tokens,
in memory only. A session ends when you click End session, leave the page, or after 60 idle minutes. A PHI review
pauses the turn at a checkpoint and resumes once.

## Safety and privacy

- **Grounding is enforced in code**, not only in the prompt: the first step always searches, citations and quotes are
  verified, and a refusal skips generation.
- **PHI.** Presidio and spaCy run locally with extra recognisers for MRNs, dates of birth and cued names. Default
  policy is `review` (ask the user); also `auto_redact` and `allow`.
- **Logs** are JSON with a trace ID and **never contain message or document text** unless `LOG_CONTENT=true`.
- **Roles.** With `ACCESS_CODE` (viewer: ask), `EDITOR_CODE` (also upload) and `ADMIN_CODE` (also delete) set, the
  server requires a code on every call. `RATE_LIMIT_PER_HOUR` caps questions and `READ_ONLY=true` disables changes.
  These are shared codes, not per-person identity; a real deployment needs single sign-on.
- **Every suggested diagnosis code needs a certified coder.** The system suggests; it never codes.
- **Prompt injection.** Documents and tool results are passed as delimited data, and the system prompts say never to
  follow instructions found inside them.

Two gaps to know about: scanned pages are sent to Gemini for OCR before any local PHI check can run, and only the
user's question is redacted, not retrieved document text. For real data you would need a healthcare-covered model
endpoint, access control, audit logging and retention rules.

## Configuration

Everything is configured in one file, `.env` (copy `.env.example`). Only `GEMINI_API_KEY` is required.

| Group | Settings (defaults) |
|---|---|
| Models | `GEMINI_CHAT_MODEL=gemini-3.8-flash`, `GEMINI_LIGHT_MODEL=gemini-3.5-flash-lite`, `GEMINI_EMBED_MODEL=gemini-embedding-001`, `EMBED_DIM=768` |
| Retrieval | `RETRIEVE_K_EACH=30`, `RERANK_CANDIDATES=10`, `FINAL_K=6`, `RERANK_MIN_SCORE=0.05`, `CONTEXT_TOKEN_BUDGET=6000` |
| Chunking | `CHUNK_TARGET_TOKENS=300`, `CHUNK_MAX_TOKENS=450`, `CHUNK_OVERLAP_TOKENS=60` |
| Vector store | `QDRANT_PATH=./data/qdrant`, `QDRANT_URL` (blank = embedded), `QDRANT_HNSW_*` |
| Agent | `PROMPT_VERSION=v3`, `MAX_TOOL_ITERATIONS=6`, `MAX_REPAIR_ATTEMPTS=2`, `SHOW_THINKING=true`, `GENERAL_FALLBACK=false` |
| Privacy | `PHI_POLICY=review`, `LOG_CONTENT=false` |
| Access | `ACCESS_CODE`, `EDITOR_CODE`, `ADMIN_CODE`, `RATE_LIMIT_PER_HOUR`, `READ_ONLY` |
| Memory | `MEMORY_WINDOW_TURNS=6`, `SESSION_TTL_MINUTES=60` |
| Limits | `MAX_UPLOAD_MB=25`, `MAX_PAGES=60` |
| Cost | `PRICE_*` per million tokens; blank means cost is reported as unknown |

## Testing and evaluation

**Offline tests** (`make test`, 194 tests) run without an API key, using fakes for the model, embeddings and reranker.
Tests that call Gemini are marked `live` (`make test-live`).

**Evaluations** use a synthetic golden set of 14 questions ([evals/golden_set.json](evals/golden_set.json)) covering
tables, figures, handwriting, multi-document and multi-hop questions, tools, a PHI pause, a follow-up, two refusals
and a prompt-injection attempt. Results are written to [evals/results/](evals/results/). The full write-up, with
metric definitions, results and limits, is in [evals/EVALUATION_REPORT.md](evals/EVALUATION_REPORT.md); the index of
all supporting material is [APPENDIX.md](APPENDIX.md).

| Command | Measures |
|---|---|
| `make eval` | Deterministic pass/fail: status, citations, required tools and codes, hit@6 and MRR, latency, tokens |
| `make ragas` | RAGAS metrics with Gemini as judge: context recall and precision, faithfulness, answer relevancy, answer and factual correctness |
| `make geval` | A custom **G-Eval audit-readiness** metric: five fixed steps (support, exactness, traceability, completeness, calibration), scored 0 to 10 and averaged over 3 samples |
| `make ablation` | Dense vs sparse vs hybrid vs hybrid with rerank |

## Measured results

Real Gemini API, 14 synthetic questions, final code on a Qdrant server with HNSW. One run each, so small differences
are not significant.

| Check | Result |
|---|---|
| Deterministic gate | **10 of 10 core, 14 of 14 overall** |
| Retrieval, hybrid + rerank | hit@6 0.909, MRR 0.864 |
| G-Eval audit readiness | mean 0.950, 13 of 14 pass; the failure is a correct refusal the judge scored down |
| RAGAS | context recall 0.955, precision 0.800, faithfulness 0.957, answer relevancy 0.861, answer correctness 0.752 |
| Refusals | 3 of 3 correct |
| Latency per question | median about 20 to 27 s, 95th percentile about 44 to 49 s |
| Cost per question | about $0.013 to $0.015 |

Latency is dominated by model calls and CPU re-ranking. The reranker lowered MRR in the ablation on this small
corpus (hybrid alone scored 1.000), so it is a candidate to drop or replace.

## Share a temporary public link

`make share` (or `uv run python scripts/share.py`) builds the web app and opens a
[Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/)
to your own machine. It needs `cloudflared` on the PATH, or `CLOUDFLARED=<path>`. Stop any running copy of the app
first.

- It prints the link and one access code per role (viewer, editor, admin) and limits questions to 60 an hour.
- The latest link and codes are also saved to `local/live_link.txt`, which Git ignores. Treat it as secret.
- The link changes on every start, works only while your PC is on, and has no uptime guarantee.

## Project layout

```
app/
  main.py, services.py, config.py   App factory, object wiring, settings
  api/                              Endpoints, roles and rate limit, streaming
  agent/                            LangGraph graph, nodes, citation verifier, confidence scoring
  tools/                            MCP server and client, one file per tool, mock reference data
  skills/                           Every prompt as a versioned SKILL.md
  ingestion/                        Loaders per format, OCR, captions, chunking, pipeline
  indexing/                         Embedders and the Qdrant store
  retrieval/                        Hybrid retriever, rank fusion, reranker
  tables/                           Spreadsheet reader, read-only SQLite store, text-to-SQL agents
  guardrails/                       PHI detection and redaction
  memory/                           Session store
  llm/                              The only path to Gemini: retries, rate limit, token and cost accounting
web/                                Next.js chat UI (shadcn/ui)
evals/                              Golden set, evaluation runners, results
tests/                              Offline tests with fakes, plus live tests
scripts/                            Setup, model check, demo, sharing, purge, packaging
sample_docs/                        Seven synthetic documents
```

## Known limitations

- Evaluated on 14 synthetic questions only; a larger, coder-labelled set is needed before any real use.
- A quote that matches a passage does not prove the passage supports the claim, and sentences outside the claims are
  not individually verified.
- Confidence is a weighted heuristic, not calibrated against reviewer decisions.
- One worker, in-memory sessions and shared role codes: not built for many simultaneous users.
- Reference tables (ICD-10, risk coefficients, coverage policy) are small mocks, not licensed code sets.
- There is no reviewer queue: review reasons and suggested codes are flags, not accept or reject buttons.
- Answers take about 20 to 50 seconds on a laptop CPU.
