# CLAUDE.md: instructions for Claude Code in this repo

**The full specification is `BUILD_GUIDE.md`. Read all of it before writing code.** This file only holds
the working rules.

## Mission
Build the RAAPID grounded clinical RAG service described in `BUILD_GUIDE.md`: FastAPI + LangGraph +
Gemini + embedded Qdrant + a Next.js chat UI, with RAGAS evals and the RAAPID deliverables. Deadline:
one day of build.

## How to work
1. Follow the phases in `BUILD_GUIDE.md` Part B in order (P0 to P8). Record work in the build log of `RAAPID_AI.md`.
2. Finish each phase by running its acceptance check and the offline tests, then commit.
3. P3 is the **core checkpoint**. Every assignment requirement must work there before you add anything
   from P4 onward. Later phases must not break it (re-run `make eval` after P4, P5 and P7).
4. If you fall behind, cut features in the order in `BUILD_GUIDE.md` section 12.3 and never cut the "never cut" list.
5. Before you use a library API you are unsure of (LangGraph `interrupt`/`Command`, qdrant-client
   sparse vectors, FastEmbed, RAGAS metric imports, `google-genai`, `langchain-google-genai` structured
   output), check its current docs or installed source. Versions move fast.
6. Verify Gemini model IDs with `scripts/check_models.py` before relying on them.

## Conventions
- Python 3.12, `uv`, type hints everywhere, Pydantic v2, `ruff` for lint and format.
- All config comes from the single root `.env` via `app/config.py`. No other env files, including for `web/`.
- Every Gemini call goes through `app/llm/gemini.py` (retries, rate limit, token + cost accounting).
- Offline tests must pass without `GEMINI_API_KEY`. Live tests are marked `@pytest.mark.live`.
- Never log message or document content unless `LOG_CONTENT=true`. Never log PHI entity values.
- Use only the synthetic identities from `sample_docs/` in tests and examples.
- Prompts live as skills, `app/skills/<name>/SKILL.md`, with a version in the frontmatter.
- Tools are served by the MCP server in `app/tools/server.py`; add new tools there.
- Qdrant runs embedded: one process, one Uvicorn worker. Ingestion goes through the API.

## Required outputs besides code
`RAAPID_AI.md` (the single descriptive knowledge file, `BUILD_GUIDE.md` section 15), `README.md`,
`docs/ARCHITECTURE_NOTE.md` (+ PDF), `RAAPID_AI_TASK2.md` (+ PDF in `docs/`), `docs/PROMPTS.md`,
`docs/EVAL_REPORT.md`, `docs/DEMO_TRANSCRIPT.md`, `docs/VIDEO_SCRIPT.md`.

> Note: in this repository the build guide referred to above as `BUILD_GUIDE.md` is the file `project.md`.
