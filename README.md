# RAAPID Grounded Clinical RAG

A local, grounded question-answering service for clinical and payer-policy documents, built on **synthetic data only**.

**Status: phase P0 of P8 (scaffold and sample data).** See [PROGRESS.md](PROGRESS.md).

## Quick start

Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and, from phase P6, Node.js 20+.

```bash
cp .env.example .env     # then paste GEMINI_API_KEY into .env
make setup               # Python dependencies and local models
make check-models        # confirm the Gemini model IDs exist for your key
make test                # offline tests, no key needed
make api                 # http://127.0.0.1:8000/api/health
```

On Windows use `mingw32-make`, or run the commands listed in [PROJECT_KNOWLEDGE.md](PROJECT_KNOWLEDGE.md).

Full description, decisions and build log: [PROJECT_KNOWLEDGE.md](PROJECT_KNOWLEDGE.md).
