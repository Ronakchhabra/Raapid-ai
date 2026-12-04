"""Shared evaluation plumbing: the golden set, running one item, and the deterministic checks."""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent.graph import TurnOutcome  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.memory.session_store import Turn  # noqa: E402
from app.retrieval.retriever import RetrievalMode  # noqa: E402
from app.services import Services, build_services  # noqa: E402

RESULTS = ROOT / "evals" / "results"
CORE_PASS_MARK = 8


def golden_items(max_items: int | None = None, core_only: bool = False) -> list[dict]:
    items = json.loads((ROOT / "evals" / "golden_set.json").read_text(encoding="utf-8"))["items"]
    items = [i for i in items if i["core"] or not core_only]
    return items[:max_items]


def open_services(settings: Settings | None = None) -> Services:
    """Open the corpus for an evaluation run, ingesting the sample documents if the store is empty."""
    settings = settings or get_settings()
    if not settings.has_api_key:
        raise SystemExit("GEMINI_API_KEY is not set. Add it to .env; evaluations call the real model.")
    services = build_services(settings)
    for path in sorted((ROOT / "sample_docs").glob("*.*")):
        record = services.pipeline.ingest_path(path)  # unchanged files are skipped
        if record.status != "ready":
            print(f"warning: {record.name}: {record.status} {record.error or record.warnings}")
    return services


async def run_item(
    services: Services, item: dict, mode: RetrievalMode = "hybrid_rerank", prompt_version: str | None = None
) -> tuple[TurnOutcome, bool]:
    """Run one golden item (including multi-turn and PHI-interrupt items). Returns (outcome, interrupted)."""
    history: list[dict] = []
    interrupted = False
    outcome = None
    for message in item.get("turns") or [item["question"]]:
        thread = f"eval:{item['id']}:{uuid.uuid4().hex[:8]}"
        outcome = await services.runner.run(
            thread,
            message,
            history=history,
            phi_policy="review" if item.get("expect_interrupt") else "allow",
            prompt_version=prompt_version,
            mode=mode,
        )
        if outcome.review is not None:
            interrupted = True
            outcome = await services.runner.resume(thread, item.get("resume_decision", "redact"), mode)
        documents = sorted({c.doc_name for c in outcome.answer.citations})
        history.append(Turn(outcome.effective_message, outcome.answer.answer, documents).as_dict())
    return outcome, interrupted


def _matches(name: str, expected: str) -> bool:
    return any(name.startswith(prefix) for prefix in expected.split("|"))


def check_item(item: dict, outcome: TurnOutcome, interrupted: bool) -> dict[str, bool]:
    """The deterministic checks of spec 14.2. The answer already passed schema validation to exist."""
    answer = outcome.answer
    cited = [c.doc_name for c in answer.citations]
    called = {t.tool for t in answer.tool_calls}
    codes = {c.code for c in answer.suggested_codes}
    checks = {
        "status": answer.status in item["expected_status"].split("|"),
        "documents": all(any(_matches(name, e) for name in cited) for e in item["expected_docs"]),
        "tools": set(item["expected_tools"]) <= called,
        "codes": all(code in codes or code in answer.answer for code in item["expected_codes"]),
    }
    if item.get("expect_image_citation"):
        checks["image_citation"] = bool(answer.images)
    if item.get("expect_interrupt"):
        checks["interrupt"] = interrupted
    return checks


def retrieval_metrics(services: Services, items: list[dict], mode: RetrievalMode = "hybrid_rerank") -> dict:
    """Document-level hit@k and mean reciprocal rank over the items that name expected documents."""
    hits, reciprocal, rows = 0, 0.0, []
    scored = [i for i in items if i["expected_docs"]]
    for item in scored:
        results = services.retriever.search(item["question"], mode=mode)
        rank = next(
            (n for n, r in enumerate(results, 1) if any(_matches(r.doc_name, e) for e in item["expected_docs"])), None
        )
        hits += rank is not None
        reciprocal += 1 / rank if rank else 0
        rows.append({"id": item["id"], "first_relevant_rank": rank, "returned": len(results)})
    n = max(len(scored), 1)
    return {"items": len(scored), "hit_at_k": round(hits / n, 3), "mrr": round(reciprocal / n, 3), "rows": rows}


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q / 100 * (len(ordered) - 1)))] if ordered else 0.0


def write_report(kind: str, data: dict, markdown: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stem = RESULTS / f"{kind}_{datetime.now():%Y%m%d_%H%M%S}"
    stem.with_suffix(".json").write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown, encoding="utf-8")
    return stem.with_suffix(".md")


def table(headers: list[str], rows: list[list[object]]) -> str:
    lines = [f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}"]
    lines += [f"| {' | '.join(str(c) for c in row)} |" for row in rows]
    return "\n".join(lines)
