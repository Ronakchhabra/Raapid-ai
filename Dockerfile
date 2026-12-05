# The API for a single-instance deployment (Qdrant runs embedded: one process, one worker).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data \
    QDRANT_PATH=/app/data/qdrant \
    MODEL_CACHE_DIR=/app/models \
    TIKTOKEN_CACHE_DIR=/app/models/tiktoken

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Local models are baked in: downloading them at start-up would make every cold start slow.
COPY app ./app
COPY scripts/warmup_models.py ./scripts/
RUN python scripts/warmup_models.py && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY sample_docs ./sample_docs
COPY deploy/seed ./data

# The platform sets PORT. No secrets are built into the image: they arrive as environment variables.
ENV HF_HUB_OFFLINE=1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
