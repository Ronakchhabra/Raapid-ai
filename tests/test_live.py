"""Tests against the real Gemini API: `make test-live`. They skip when .env has no key."""

from __future__ import annotations

import sys

import pytest

from app.config import get_settings
from app.llm import gemini
from app.services import build_services
from evals.common import ROOT, check_item, golden_items, run_item
from tests.conftest import SAMPLES, make_settings

pytestmark = pytest.mark.live
ITEMS = {i["id"]: i for i in golden_items()}


@pytest.fixture(scope="module")
def key() -> str:
    value = get_settings().gemini_api_key.get_secret_value().strip()
    if not value:
        pytest.skip("GEMINI_API_KEY is not set in .env")
    return value


@pytest.fixture(scope="module")
def live_services(key, tmp_path_factory):
    services = build_services(make_settings(tmp_path_factory.mktemp("live"), gemini_api_key=key))
    for path in sorted(SAMPLES.glob("*.*")):
        record = services.pipeline.ingest_path(path)
        assert record.status == "ready", f"{path.name}: {record.status} {record.error} {record.warnings}"
    yield services
    services.store.close()


def test_configured_models_exist(key):
    settings = get_settings()
    missing = set(settings.configured_models().values()) - gemini.list_available_models(settings)
    assert not missing, f"not available for this key: {sorted(missing)}"


@pytest.mark.parametrize("item_id", ["E01", "E05", "E09", "E12"])
async def test_golden_item(live_services, item_id):
    outcome, interrupted = await run_item(live_services, ITEMS[item_id])
    checks = check_item(ITEMS[item_id], outcome, interrupted)
    assert all(checks.values()), f"{checks}\n{outcome.answer.model_dump_json(indent=2)}"


async def test_geval_judge_returns_a_score(live_services):
    sys.path.insert(0, str(ROOT / "evals"))
    from run_geval import case_for, evaluate_case, gemini_judge

    outcome, _ = await run_item(live_services, ITEMS["E01"])
    result = evaluate_case(case_for(ITEMS["E01"], outcome), gemini_judge(live_services.settings), samples=1)
    assert result["score"] is not None, result["errors"]
