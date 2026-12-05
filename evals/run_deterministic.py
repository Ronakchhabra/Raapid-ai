"""Deterministic pass/fail suite over the golden set (spec 14.2). Exit code 0 means the gate passed."""

from __future__ import annotations

import argparse
import asyncio

from common import (
    CORE_PASS_MARK,
    check_item,
    golden_items,
    open_services,
    percentile,
    retrieval_metrics,
    run_item,
    table,
    write_report,
)


async def evaluate(args) -> int:
    items = golden_items(args.max_items, args.core_only)
    services = open_services()
    rows, results = [], []
    try:
        for item in items:
            try:
                outcome, interrupted = await run_item(services, item, args.mode, args.prompt_version)
                checks = check_item(item, outcome, interrupted)
                answer = outcome.answer
                result = {
                    "id": item["id"],
                    "core": item["core"],
                    "passed": all(checks.values()),
                    "checks": checks,
                    "status": answer.status,
                    "latency_ms": answer.meta.latency_ms["total"],
                    "tokens_in": answer.meta.tokens_in,
                    "tokens_out": answer.meta.tokens_out,
                    "cost_usd": answer.meta.est_cost_usd,
                    "rerank_scores": [c["rerank_score"] for c in outcome.retrieved],
                    "answer": answer.model_dump(),
                }
            except Exception as exc:  # noqa: BLE001 - one failing item must not hide the others
                result = {
                    "id": item["id"],
                    "core": item["core"],
                    "passed": False,
                    "checks": {},
                    "status": f"error: {type(exc).__name__}",
                }
            results.append(result)
            failed = ", ".join(k for k, ok in result["checks"].items() if not ok)
            rows.append(
                [item["id"], item["category"], result["status"], "PASS" if result["passed"] else "FAIL", failed]
            )
            print(*rows[-1])
        retrieval = retrieval_metrics(services, items, args.mode)
    finally:
        services.store.close()

    core = [r for r in results if r["core"]]
    core_passed = sum(r["passed"] for r in core)
    done = [r for r in results if "latency_ms" in r]
    summary = {
        "prompt_version": args.prompt_version or services.settings.prompt_version,
        "retrieval_mode": args.mode,
        "core_passed": f"{core_passed}/{len(core)}",
        "all_passed": f"{sum(r['passed'] for r in results)}/{len(results)}",
        "hit_at_6": retrieval["hit_at_k"],
        "mrr": retrieval["mrr"],
        "latency_ms_p50": percentile([r["latency_ms"] for r in done], 50),
        "latency_ms_p95": percentile([r["latency_ms"] for r in done], 95),
        "avg_tokens_in": round(sum(r["tokens_in"] for r in done) / max(len(done), 1)),
        "avg_tokens_out": round(sum(r["tokens_out"] for r in done) / max(len(done), 1)),
    }
    markdown = "# Deterministic evaluation\n\n" + table(["metric", "value"], [list(p) for p in summary.items()])
    markdown += "\n\n" + table(["id", "category", "status", "result", "failed checks"], rows) + "\n"
    path = write_report("deterministic", {"summary": summary, "retrieval": retrieval, "items": results}, markdown)
    print(f"\ncore {summary['core_passed']}, hit@6 {summary['hit_at_6']}, MRR {summary['mrr']}\nreport: {path}")
    required = min(CORE_PASS_MARK, len(core))
    return 0 if core_passed >= required else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-items", type=int)
    parser.add_argument("--core-only", action="store_true")
    parser.add_argument("--prompt-version", choices=["v1", "v2", "v3"])
    parser.add_argument("--mode", default="hybrid_rerank", choices=["dense", "sparse", "hybrid", "hybrid_rerank"])
    return asyncio.run(evaluate(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
