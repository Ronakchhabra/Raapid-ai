"""The Gemini embedder under the concurrency that parallel tool calls produce."""

import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from app.indexing.embeddings import GeminiDenseEmbedder
from app.llm import gemini
from tests.conftest import make_settings


def test_parallel_queries_share_one_client(tmp_path, monkeypatch):
    created = []

    def slow_client(settings):
        time.sleep(0.05)  # widen the window in which a second thread could build its own client
        reply = SimpleNamespace(embeddings=[SimpleNamespace(values=[0.0])])
        models = SimpleNamespace(embed_content=lambda **_: reply)
        created.append(models)
        return SimpleNamespace(models=models)

    monkeypatch.setattr(gemini, "genai_client", slow_client)
    embedder = GeminiDenseEmbedder(make_settings(tmp_path))
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(embedder.embed_query, ["a", "b", "c", "d"]))
    assert len(created) == 1
