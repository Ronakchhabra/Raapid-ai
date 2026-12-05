"""Application settings, read from the single root `.env` file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolved from this file, so settings load the same from any working directory.
REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # Required (but optional at load time: a missing key must never crash startup)
    gemini_api_key: SecretStr = SecretStr("")

    # Models
    gemini_chat_model: str = "gemini-3.8-flash"
    gemini_light_model: str = "gemini-3.5-flash-lite"
    gemini_ocr_model: str = "gemini-3.8-flash"
    gemini_vision_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    gemini_max_concurrency: int = 4
    llm_temperature: float = 0.0

    # Local models
    sparse_model: str = "Qdrant/bm25"
    rerank_model: str = "BAAI/bge-reranker-base"
    semantic_chunk_model: str = "BAAI/bge-small-en-v1.5"
    model_cache_dir: str = ""  # blank = <data_dir>/models

    # Vector store
    qdrant_path: str = "./data/qdrant"
    qdrant_url: str = ""
    qdrant_collection: str = "clinical_docs"
    # HNSW index of the dense vectors. Used only with a Qdrant server (QDRANT_URL); embedded mode searches exactly.
    qdrant_hnsw_m: int = 16  # graph links per vector
    qdrant_hnsw_ef_construct: int = 100  # candidates considered while building
    qdrant_hnsw_ef_search: int = 128  # candidates considered while searching
    # Below this many KB of vectors Qdrant scans instead of using the graph. Lower it (min 10) to see HNSW on a
    # small corpus.
    qdrant_hnsw_threshold_kb: int = 10_000

    # Chunking
    chunk_target_tokens: int = 300
    chunk_min_tokens: int = 80
    chunk_max_tokens: int = 450
    chunk_overlap_tokens: int = 60
    semantic_breakpoint_pctl: float = 90
    xlsx_rows_per_chunk: int = 25
    ocr_min_text_chars: int = 80

    # Retrieval
    retrieve_k_each: int = 30
    rrf_k: int = 60
    rerank_candidates: int = 10
    final_k: int = 6
    rerank_min_score: float = 0.05
    context_token_budget: int = 6000

    # Agent
    prompt_version: str = "v3"
    max_tool_iterations: int = 6
    show_thinking: bool = True  # stream the model's thought summaries to the chat UI (never logged)
    max_repair_attempts: int = 2
    tool_timeout_s: float = 8.0
    search_timeout_s: float = 60.0  # includes embedding and CPU reranking
    sql_timeout_s: float = 90.0  # the whole text-to-SQL run, several model calls
    sql_query_limit_s: float = 5.0  # one query inside SQLite
    sql_max_rows: int = 50
    sql_max_fixes: int = 2
    mock_tool_timeout: bool = False
    mock_tool_failure_rate: float = 0.0

    # Also serve the MCP tools at /mcp on the API port, for external MCP clients. Admin role only; those
    # clients bypass the agent, including its personal-data checkpoint, so this is off by default.
    mcp_http: bool = False

    # Guardrails
    phi_policy: Literal["review", "auto_redact", "allow"] = "review"
    phi_score_threshold: float = 0.6
    log_content: bool = False

    # After a refusal, also show the model's general knowledge, apart and labelled unverified
    general_fallback: bool = False

    # Access and public deployment (all off for local use). Each code grants one role.
    access_code: SecretStr = SecretStr("")  # viewer: ask questions
    editor_code: SecretStr = SecretStr("")  # editor: also upload
    admin_code: SecretStr = SecretStr("")  # admin: also delete
    rate_limit_per_hour: int = 0  # 0 = no limit
    read_only: bool = False  # disables upload and delete

    # Session memory
    memory_window_turns: int = 6
    memory_summary_max_tokens: int = 250
    session_ttl_minutes: int = 60

    # Ingestion
    max_upload_mb: int = 25
    max_pages: int = 60
    auto_ingest_samples: bool = True
    data_dir: str = "./data"

    # Cost accounting (USD per 1M tokens). Blank = unknown, cost is then reported as null.
    price_chat_in: float | None = None
    price_chat_out: float | None = None
    price_light_in: float | None = None
    price_light_out: float | None = None
    price_embed_in: float | None = None

    # Evals
    ragas_judge_model: str = "gemini-3.5-flash-lite"
    ragas_max_workers: int = 2

    # Servers
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    backend_url: str = "http://127.0.0.1:8000"
    web_port: int = 3000

    @field_validator(
        "price_chat_in", "price_chat_out", "price_light_in", "price_light_out", "price_embed_in", mode="before"
    )
    @classmethod
    def _blank_price_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @property
    def has_api_key(self) -> bool:
        return bool(self.gemini_api_key.get_secret_value().strip())

    @staticmethod
    def resolve(path: str) -> Path:
        """Resolve a configured path against the repo root (not the current directory)."""
        p = Path(path)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()

    @property
    def has_access_codes(self) -> bool:
        return any(c.get_secret_value() for c in (self.access_code, self.editor_code, self.admin_code))

    @property
    def tables_path(self) -> Path:
        return self.data_path / "tables.db"

    @property
    def data_path(self) -> Path:
        return self.resolve(self.data_dir)

    @property
    def qdrant_dir(self) -> Path:
        return self.resolve(self.qdrant_path)

    @property
    def media_path(self) -> Path:
        return self.data_path / "media"

    @property
    def cache_path(self) -> Path:
        return self.data_path / "cache"

    @property
    def registry_path(self) -> Path:
        return self.data_path / "registry.json"

    @property
    def model_cache_path(self) -> Path:
        return self.resolve(self.model_cache_dir) if self.model_cache_dir.strip() else self.data_path / "models"

    def configured_models(self) -> dict[str, str]:
        return {
            "chat": self.gemini_chat_model,
            "light": self.gemini_light_model,
            "ocr": self.gemini_ocr_model,
            "vision": self.gemini_vision_model,
            "embed": self.gemini_embed_model,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
