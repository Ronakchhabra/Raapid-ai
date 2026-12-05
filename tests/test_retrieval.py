"""Rank fusion and the hybrid retriever over the ingested sample corpus."""

from __future__ import annotations

import pytest

from app.retrieval.fusion import rrf


def test_rrf_ordering_weights_and_single_list_items():
    fused = dict(rrf([["a", "b", "c"], ["b", "a", "d"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62) == pytest.approx(fused["b"])
    assert [i for i, _ in rrf([["a", "b"], ["b", "a"]])] == ["a", "b"]  # tie keeps first-seen order
    assert fused["d"] == pytest.approx(1 / 63) and fused["d"] < fused["a"]
    assert rrf([["a"], ["b"]], weights=[1, 3])[0][0] == "b"
    with pytest.raises(ValueError):
        rrf([["a"]], weights=[1, 2])


@pytest.mark.parametrize("mode", ["dense", "sparse", "hybrid", "hybrid_rerank"])
def test_modes_return_labelled_scores(services, mode):
    hits = services.retriever.search("Northwind CGM coverage criteria", mode=mode)
    assert 0 < len(hits) <= services.settings.final_k
    assert (hits[0].rrf_score is not None) == mode.startswith("hybrid")
    assert (hits[0].rerank_score is not None) == (mode == "hybrid_rerank")


def test_bm25_finds_exact_codes(services):
    top = services.retriever.search("N18.4 mock coefficient", mode="sparse")[0]
    assert "N18.4" in top.text


def test_filters(services):
    hits = services.retriever.search("trend figure", mode="hybrid", filters={"modality": ["image"]})
    assert hits and all(h.modality == "image" and h.image_url.startswith("/api/media/") for h in hits)


def test_threshold_drops_irrelevant_results(services):
    assert services.retriever.search("zzqx wvvk plmnb") == []


def test_a_named_document_keeps_its_best_passages(services):
    name = "04_clinic_note_alvarez_t2dm_ckd.docx"
    hits = services.retriever.search("zzqx wvvk plmnb", filters={"doc_name": [name]})
    assert 0 < len(hits) <= 3 and {h.doc_name for h in hits} == {name}
    assert services.retriever.search("zzqx wvvk plmnb", filters={"doc_name": ["missing.pdf"]}) == []
    assert services.retriever.search("zzqx wvvk plmnb", filters={"modality": ["table"]}) == []


def test_context_budget_limits_results(services):
    services.settings.context_token_budget = 10
    assert len(services.retriever.search("diabetes insulin", mode="hybrid")) == 1


def test_no_phi_values_are_stored(services):
    points, _ = services.store.client.scroll(services.store.collection, limit=500, with_payload=True)
    types = {t for p in points for t in p.payload["phi_entities"]}
    assert "MRN" in types and all(not t.startswith("SYN-") for t in types)
