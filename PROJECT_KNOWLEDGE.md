# Project knowledge: RAAPID Grounded Clinical RAG

> **Current status: phase P0 of P8 is complete.** This file grows with each phase. It describes only what has
> been built and checked; planned work is listed separately and labelled as planned. The full specification is
> [project.md](project.md).

All names, MRNs, clinics, payers, policies and risk coefficients in this repository are invented.

## 1. What this is and the problem it solves

Risk-adjustment and payer teams answer questions from mixed document sets: discharge summaries, scanned
handwritten notes, coding guidelines, coverage policies, lab spreadsheets and training decks. An answer is only
useful if it can be traced to the source, and an unsupported answer is a compliance risk.

The target is a local micro-service that ingests those formats, retrieves only relevant passages, answers
strictly from them with citations and schema-validated JSON, calls tools, refuses when evidence is missing, and
routes sensitive or uncertain cases to a human.

## 2. Quick start

| Step | `make` target | Raw command |
|---|---|---|
| Create config | | `cp .env.example .env`, then paste `GEMINI_API_KEY` |
| Install | `make setup` | `uv sync` ; `uv run python scripts/setup_web.py` ; `uv run python scripts/warmup_models.py` |
| Verify model IDs | `make check-models` | `uv run python scripts/check_models.py` |
| Offline tests | `make test` | `uv run pytest -q` |
| Lint | `make lint` | `uv run ruff check app tests scripts evals` |
| Run the API | `make api` | `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app --workers 1` |
| Regenerate samples | | `uv run python scripts/generate_samples.py` |

## 3. Build log: what was done, step by step, and why

### Phase P0: scaffold and sample data (complete)

| # | What was done | Why |
|---|---|---|
| 1 | Extended `.gitignore` | Keep the key, runtime data, virtualenv and generated assets out of git |
| 2 | Extracted `CLAUDE.md`, `.env.example`, `scripts/generate_samples.py` and `evals/golden_set.json` from `project.md` with a script | The spec asks for verbatim copies; extracting them avoids retyping errors |
| 3 | Wrote `pyproject.toml` and locked dependencies with `uv` | Reproducible installs; spaCy's English model is pinned as a wheel URL so there is no separate download step |
| 4 | Created the package layout from spec section 5 | Each later phase has a fixed place for its code |
| 5 | `app/config.py` | One typed source of configuration; a missing key never crashes startup |
| 6 | `app/logging.py` | JSON logs with a trace ID; message and document content is dropped unless `LOG_CONTENT=true` |
| 7 | `app/main.py`, `app/api/health.py`, `app/schemas/api.py` | A running service whose health endpoint says exactly what is missing |
| 8 | `app/llm/gemini.py` | One place for retries, concurrency limits and token and cost accounting |
| 9 | `tests/fakes.py`, `tests/conftest.py`, `tests/test_p0_smoke.py` | Tests must pass offline, without a key |
| 10 | `scripts/check_models.py`, `scripts/warmup_models.py` | Gemini model names change; local models are downloaded once, up front |
| 11 | Generated the 7 synthetic documents | A corpus with text, tables, charts, diagrams, handwriting, spreadsheets and slides, with no real PHI |
| 12 | Wrote the 14-item golden evaluation set | Defines "correct" before the system exists |
| 13 | `Makefile`, `scripts/dev.py`, `scripts/setup_web.py`, `scripts/purge.py` | One command per task, working on Windows as well |

**Checks run for P0**

| Check | Result |
|---|---|
| `mingw32-make setup` | Passed. BM25, `bge-small-en-v1.5` and `bge-reranker-base` downloaded and ran |
| `make test` (offline, no key) | 11 passed |
| `ruff check` | Passed |
| `GET /api/health` on a running server | 200, `gemini: missing_key`, `qdrant: not_initialised` (the vector store arrives in P1) |
| `check-models` without a key | Stops with a clear instruction. **Not yet verified against a real key** |

**Observations carried into later phases**

- The reranker returns raw logits (4.08 for a relevant passage, -10.19 for an irrelevant one). The configured
  threshold `RERANK_MIN_SCORE=0.05` assumes a 0 to 1 scale, so P1 will apply a sigmoid.
- `01_discharge_summary_okafor_chf_copd.pdf` renders as 4 pages (the BNP chart flows onto page 2). The scanned
  handwritten addendum is the last page and has no native text apart from the footer, so it will be routed to OCR.

### Planned, not yet built

P1 text ingestion and hybrid retrieval; P2 agent; P3 deterministic evaluation (core checkpoint); P4 multimodal
ingestion; P5 PHI review and session memory; P6 web UI; P7 RAGAS and ablation; P8 final documents.

## 4. File-by-file reference

| File | What it contains | Why it exists |
|---|---|---|
| `project.md` | The full specification (input to the build) | Single source of truth |
| `CLAUDE.md` | Working conventions (spec Appendix C, plus one line naming the spec file) | Keeps later sessions consistent |
| `PROGRESS.md` | Phase checklist | Shows what is done |
| `README.md` | Short overview and quick start | Entry point |
| `PROJECT_KNOWLEDGE.md` | This file | Descriptive record for reviewers |
| `.env.example` | The only configuration template; the key is blank | No secrets in git |
| `.gitignore` | Ignore rules | Keeps secrets and generated files out |
| `.gitattributes` | Marks PDF and Office files as binary; LF line endings | Stops git from corrupting sample documents on Windows |
| `Makefile` | Task shortcuts | Same commands everywhere |
| `pyproject.toml`, `uv.lock` | Dependencies and tool settings | Reproducible environment |
| `app/config.py` | `Settings` read from `.env`; paths resolved from the repo root | Works from any working directory |
| `app/logging.py` | JSON formatter, `trace_id`, content redaction (exception messages count as content) | PHI-safe logs |
| `app/main.py` | App factory, lifespan, `x-trace-id` middleware | Service entry point |
| `app/api/health.py` | `GET /api/health` | Reports key, model and store status without exposing the key |
| `app/schemas/api.py` | `HealthResponse` | Typed API contract |
| `app/llm/gemini.py` | Model factories, semaphore, retry on 429/5xx, usage and cost tracking | Single path to the LLM |
| `app/**/__init__.py` | Package markers for modules built in later phases | Layout from spec section 5 |
| `scripts/generate_samples.py` | Builds `sample_docs/` (spec Appendix A) | Reproducible synthetic corpus |
| `scripts/check_models.py` | Verifies configured model IDs | Catches renamed models early |
| `scripts/warmup_models.py` | Downloads and smoke-tests local models | No surprise downloads at query time |
| `scripts/setup_web.py` | Installs frontend packages once `web/` exists | `make setup` works before P6 |
| `scripts/dev.py` | Starts API and web together | Cross-platform `make dev` |
| `scripts/purge.py` | Deletes vectors, media, cache and registry; keeps model weights | Data removal in one command |
| `sample_docs/01_discharge_summary_okafor_chf_copd.pdf` | CHF/COPD discharge: text, tables, BNP chart, scanned handwritten page | Mixed native and scanned PDF |
| `sample_docs/02_handwritten_progress_note_mockwell.pdf` | Fully scanned handwritten note | OCR only |
| `sample_docs/03_risk_adjustment_documentation_guideline.pdf` | Coding guideline (MEAT, specificity, review rules) | Long text chunking |
| `sample_docs/04_clinic_note_alvarez_t2dm_ckd.docx` | Diabetes and CKD note with two figures | Tables and image citations |
| `sample_docs/05_payer_policy_cgm_coverage_northwind.docx` | Mock CGM coverage policy | Coverage-criteria tool |
| `sample_docs/06_lab_results_and_code_reference.xlsx` | Labs, mock ICD-10 reference, medications, chart | Spreadsheet ingestion and calculator tool |
| `sample_docs/07_coding_training_meat_radv.pptx` | Training slides, diagram, chart, speaker notes | Slide ingestion |
| `evals/golden_set.json` | 10 core and 4 extended evaluation items | Pass/fail definition |
| `evals/results/` | Evaluation reports (empty until P3) | History of runs |
| `tests/fakes.py` | Fake chat model, embedder and reranker | Offline testing |
| `tests/conftest.py` | Isolated test settings | Tests never touch the real `.env` or data |
| `tests/test_p0_smoke.py` | 11 tests: config, health, corpus, golden set, log redaction, retries, cost | P0 acceptance |

## 5. Differences from the specification, and why

| Difference | Reason |
|---|---|
| Spec file is `project.md`, not `BUILD_GUIDE.md` | That is the name in this repository |
| `opentelemetry-api` constrained below 1.46 | 1.46.0 broke every request under FastAPI 0.165.1 (`get_logger()` signature change) |
| Added optional `MODEL_CACHE_DIR` setting | The reranker is large; model weights can live on another drive |
| `.gitignore` uses `/data/` and un-ignores `web/lib/` | A bare `data/` would hide `app/tools/data/`, and the stock template ignores `lib/` |
| Health can report `gemini: unreachable` | Distinguishes a network or key failure from a wrong model name |
| `Makefile` includes an optional untracked `local.mk` | Machine-specific overrides stay out of the repo |
| Added `scripts/setup_web.py` and `scripts/purge.py` | Cross-platform replacements for shell one-liners |

### Setup on the build machine

Windows 11. The system drive was nearly full, so `.venv` is a junction to `D:/raapid-cache/venv`, the uv cache is
set in `local.mk`, and the local `.env` points `DATA_DIR`, `QDRANT_PATH` and `MODEL_CACHE_DIR` to
`D:/raapid-cache/` (this also keeps the embedded database out of a synced OneDrive folder). A fresh clone needs
none of this: the defaults in `.env.example` keep everything inside the project.
