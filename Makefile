# Targets from project.md section 19. On Windows use `mingw32-make <target>` or the raw commands in
# PROJECT_KNOWLEDGE.md. Put machine-specific overrides (e.g. UV_CACHE_DIR) in an untracked local.mk.
-include local.mk

PY = uv run python

.PHONY: setup check-models api web dev ingest test test-live eval ragas geval ablation demo share purge pdfs package lint

setup:
	uv sync
	$(PY) scripts/setup_web.py
	$(PY) scripts/warmup_models.py

check-models:
	$(PY) scripts/check_models.py

api:
	uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app --workers 1

web:
	npm --prefix web run dev

dev:
	$(PY) scripts/dev.py

ingest:
	$(PY) -m app.cli ingest sample_docs

test:
	uv run pytest -q

test-live:
	uv run pytest -q -m live

lint:
	uv run ruff check app tests scripts evals

eval:
	$(PY) evals/run_deterministic.py

ragas:
	$(PY) evals/run_ragas.py

geval:
	$(PY) evals/run_geval.py

ablation:
	$(PY) evals/run_ablation.py

share:
	$(PY) scripts/share.py

demo:
	$(PY) scripts/demo_run.py

purge:
	$(PY) scripts/purge.py

pdfs:
	$(PY) scripts/export_pdfs.py

package:
	$(PY) scripts/package.py
