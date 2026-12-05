"""RAGAS scores with Gemini as judge (spec 14.3). Reported as scores, not as a pass/fail gate."""

from __future__ import annotations

import argparse
import asyncio
import math
from functools import partial

from common import golden_items, open_services, run_item, table, write_report
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from ragas import EvaluationDataset, RunConfig, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import (
    AnswerCorrectness,
    FactualCorrectness,
    Faithfulness,
    LLMContextPrecisionWithReference,
    LLMContextRecall,
    ResponseRelevancy,
)

METRICS = {
    "context_recall": LLMContextRecall,
    "context_precision": LLMContextPrecisionWithReference,
    # strictness is the number of replies asked for at once; the judge model allows only one
    "answer_relevancy": partial(ResponseRelevancy, strictness=1),
    "faithfulness": Faithfulness,
    "answer_correctness": AnswerCorrectness,
    "factual_correctness": FactualCorrectness,
}


def is_refusal_item(item: dict) -> bool:
    return "refused" in item["expected_status"]


async def collect(services, items: list[dict], prompt_version: str | None) -> tuple[list[dict], list[dict]]:
    rows, refusals = [], []
    for item in items:
        outcome, _ = await run_item(services, item, prompt_version=prompt_version)
        answer = outcome.answer
        if is_refusal_item(item):
            correct = answer.status in item["expected_status"].split("|")
            refusals.append({"id": item["id"], "status": answer.status, "correct": correct})
        else:
            rows.append(
                {
                    "id": item["id"],
                    "user_input": item["question"],
                    "retrieved_contexts": [c["text"] for c in outcome.retrieved] or ["(nothing retrieved)"],
                    "response": answer.answer,
                    "reference": item["reference"],
                }
            )
        print(item["id"], answer.status)
    return rows, refusals


def score_of(scores: dict, name: str) -> float | None:
    """Some metrics report under a longer column name, such as `factual_correctness(mode=f1)`."""
    return next((v for key, v in scores.items() if key == name or key.startswith(f"{name}(")), None)


def judge(settings, rows: list[dict], names: list[str]) -> list[dict]:
    key = settings.gemini_api_key.get_secret_value()
    llm = LangchainLLMWrapper(
        ChatGoogleGenerativeAI(model=settings.ragas_judge_model, google_api_key=key, temperature=0)
    )
    embeddings = LangchainEmbeddingsWrapper(
        GoogleGenerativeAIEmbeddings(model=f"models/{settings.gemini_embed_model}", google_api_key=key)
    )
    dataset = EvaluationDataset.from_list([{k: v for k, v in r.items() if k != "id"} for r in rows])
    metrics = [METRICS[n]() for n in names]
    config = RunConfig(max_workers=settings.ragas_max_workers, max_retries=5, timeout=120)
    result = evaluate(dataset=dataset, metrics=metrics, llm=llm, embeddings=embeddings, run_config=config)
    scored = []
    for row, scores in zip(rows, result.scores, strict=True):
        values = {n: score_of(scores, m.name) for n, m in zip(names, metrics, strict=True)}
        # A metric that failed (e.g. quota) comes back as NaN; report it as missing, never as zero.
        scored.append(
            {
                "id": row["id"],
                **{n: None if v is None or math.isnan(v) else round(float(v), 3) for n, v in values.items()},
            }
        )
    return scored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-items", type=int)
    parser.add_argument("--prompt-version", choices=["v1", "v2", "v3"])
    parser.add_argument("--metrics", nargs="+", default=list(METRICS), choices=list(METRICS))
    args = parser.parse_args()

    services = open_services()
    try:
        rows, refusals = asyncio.run(collect(services, golden_items(args.max_items), args.prompt_version))
    finally:
        services.store.close()
    scored = judge(services.settings, rows, args.metrics) if rows else []
    means = {}
    for name in args.metrics:
        values = [r[name] for r in scored if r[name] is not None]
        means[name] = f"{sum(values) / len(values):.3f} (n={len(values)})" if values else "not measured"
    accuracy = f"{sum(r['correct'] for r in refusals)}/{len(refusals)}" if refusals else "not measured"
    markdown = "# RAGAS evaluation\n\n" + table(["metric", "mean"], [list(p) for p in means.items()])
    markdown += f"\n\nRefusal accuracy: {accuracy}\n\n"
    markdown += table(["id", *args.metrics], [[r["id"], *[r[n] for n in args.metrics]] for r in scored]) + "\n"
    data = {
        "prompt_version": args.prompt_version or services.settings.prompt_version,
        "means": means,
        "refusal_accuracy": accuracy,
        "items": scored,
        "refusals": refusals,
    }
    print(f"report: {write_report('ragas', data, markdown)}")


if __name__ == "__main__":
    main()
