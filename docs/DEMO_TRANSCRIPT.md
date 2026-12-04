# Demo transcript

**Not recorded yet.** The demo calls the real model and no API key was available during the build.

Add `GEMINI_API_KEY` to `.env`, then run `make demo` (or `uv run python scripts/demo_run.py`). It overwrites this
file with the unedited responses for an answered question (E01), a tool-using one (E05), a refusal (E09) and a PHI
interrupt with its resumed answer (E12).
