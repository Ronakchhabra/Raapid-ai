# RAAPID Grounded Clinical RAG

A local, grounded question-answering service for clinical and payer-policy documents, built on **synthetic data only**:
FastAPI, LangGraph, Gemini, embedded Qdrant and a Next.js UI. Answers cite their sources in validated JSON, call
tools, refuse when evidence is missing, and ask a person before sending possible PHI.

**Status:** run against the real Gemini API: 14/14 evaluation questions pass; see [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md).

## Quick start

Needs Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 20.9+ and a Gemini API key.

```bash
cp .env.example .env     # paste GEMINI_API_KEY into .env
make setup
make check-models
make dev                 # http://localhost:3000
```

Uploaded Excel and CSV files can also be queried with SQL (`query_tables`).
Tools are served over MCP (`app/tools/server.py`); every prompt is a `SKILL.md` under `app/skills/`.
Chat answers stream live steps and reasoning. Access roles (viewer, editor, admin) switch on when the codes in
`.env` are set. `GENERAL_FALLBACK=true` adds labelled, unverified general knowledge after a refusal.

`make test` runs without a key. With one: `make test-live`, `make eval`, `make ragas`, `make geval`, `make demo`
(stop the API first). On Windows use `mingw32-make` or the raw commands in RAAPID_AI.md.

## Share a temporary public link

`uv run python scripts/share.py` (or `make share`) builds the web app and opens a
[Cloudflare quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/)
to your own machine; it needs `cloudflared` on PATH or `CLOUDFLARED=<path>`. Stop any running copy of the app first.
It prints the link and one access code per role (viewer, editor, admin) and limits questions to 60 an hour. The
latest link and codes are also saved to `local/live_link.txt`, which Git ignores; treat it as secret.
The link changes on every start, works only while your PC is on, and has no uptime guarantee. Synthetic data only.

## Documents

| File | For |
|---|---|
| [RAAPID_AI.md](RAAPID_AI.md) | Everything: design, reasons, build log, file reference, assignment coverage |
| [docs/ARCHITECTURE_NOTE.md](docs/ARCHITECTURE_NOTE.md) | Task 1 note (2 pages) |
| [RAAPID_AI_TASK2.md](RAAPID_AI_TASK2.md) | Task 2 answers (2 pages) |
| [docs/PROMPTS.md](docs/PROMPTS.md) | Prompt skills, techniques, v1 to v3, agent logic |
| [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md) | Evaluation method, including the G-Eval metric, and results |
