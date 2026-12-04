"""Retrieval ablation: dense vs sparse vs hybrid vs hybrid + rerank (spec 14.4)."""

from __future__ import annotations

import argparse

from common import golden_items, open_services, retrieval_metrics, table, write_report

MODES = ["dense", "sparse", "hybrid", "hybrid_rerank"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-items", type=int)
    parser.add_argument("--ragas", action="store_true", help="also judge context precision and recall (uses quota)")
    args = parser.parse_args()
    items = golden_items(args.max_items)
    services = open_services()
    results = {}
    try:
        for mode in MODES:
            results[mode] = retrieval_metrics(services, items, mode)
            if args.ragas:
                from run_ragas import judge

                rows = [
                    {
                        "id": i["id"],
                        "user_input": i["question"],
                        "reference": i["reference"],
                        "response": i["reference"],
                        "retrieved_contexts": [c.text for c in services.retriever.search(i["question"], mode=mode)]
                        or ["(nothing retrieved)"],
                    }
                    for i in items
                    if i["expected_docs"]
                ]
                names = ["context_precision", "context_recall"]
                scored = judge(services.settings, rows, names)
                for name in names:
                    values = [r[name] for r in scored if r[name] is not None]
                    results[mode][name] = round(sum(values) / len(values), 3) if values else "not measured"
            print(mode, results[mode]["hit_at_k"], results[mode]["mrr"])
    finally:
        services.store.close()
    extra = ["context_precision", "context_recall"] if args.ragas else []
    rows = [[m, r["hit_at_k"], r["mrr"], *[r[e] for e in extra]] for m, r in results.items()]
    markdown = "# Retrieval ablation\n\n" + table(["mode", "hit@6", "MRR", *extra], rows) + "\n"
    print(f"report: {write_report('ablation', results, markdown)}")


if __name__ == "__main__":
    main()
