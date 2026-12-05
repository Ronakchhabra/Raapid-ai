"""HNSW settings are sent to a Qdrant server and left out in embedded mode. The client is faked."""

from unittest.mock import MagicMock

from app.indexing import qdrant_store
from tests.conftest import make_settings


def server_store(tmp_path, monkeypatch, **overrides):
    client = MagicMock()
    client.collection_exists.return_value = False
    client.query_points.return_value.points = []
    monkeypatch.setattr(qdrant_store, "QdrantClient", lambda **kwargs: client)
    settings = make_settings(tmp_path, qdrant_url="http://localhost:6333", **overrides)
    return qdrant_store.QdrantStore(settings), client


def test_a_server_collection_gets_an_hnsw_index(tmp_path, monkeypatch):
    _, client = server_store(tmp_path, monkeypatch, qdrant_hnsw_threshold_kb=10)
    options = client.create_collection.call_args.kwargs
    assert (options["hnsw_config"].m, options["hnsw_config"].ef_construct) == (16, 100)
    assert options["hnsw_config"].full_scan_threshold == options["optimizers_config"].indexing_threshold == 10
    assert client.create_payload_index.call_count == 4


def test_only_dense_searches_set_ef(tmp_path, monkeypatch):
    store, client = server_store(tmp_path, monkeypatch)
    store.search_dense([0.0] * 768, 5)
    assert client.query_points.call_args.kwargs["search_params"].hnsw_ef == 128
    store.search_sparse(qdrant_store.SparseVector(indices=[1], values=[1.0]), 5)
    assert client.query_points.call_args.kwargs["search_params"] is None


def test_embedded_mode_has_no_index_settings(offline_settings):
    store = qdrant_store.QdrantStore(offline_settings)
    try:
        assert store._index_config() == {}
    finally:
        store.close()
