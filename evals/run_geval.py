"""Custom G-Eval metric "audit readiness": an LLM judge that follows fixed evaluation steps, then scores 0-10.

G-Eval (Liu et al., 2023) weights each score by the judge's token probabilities. Here the score is instead
the mean of several independent samples, the sampling approximation the same paper describes.

It complements the deterministic suite: the citation verifier checks claims and quotes, while this judge
also reads every sentence of the answer text, including sentences that no claim covers.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from collections.abc import Callable

from common import golden_items, open_services, run_item, table, write_report
from pydantic import BaseModel, Field

from app.agent.graph import TurnOutcome
from app.config import Settings
from app.llm import gemini
from app.skills import load_skill

JUDGE_SKILL = "judge-audit-readiness"
JUDGE_TEMPERATURE = 1.0  # samples must be able to differ for their mean to carry information
THRESHOLD = 0.7
UNSUPPORTED_CAP = 4  # enforced in code, so a lenient sample cannot pass an answer it flagged itself


class Verdict(BaseModel):
    step_findings: list[str] = Field(description="One finding per evaluation step, in order")
    unsupported_statements: list[str] = Field(description="Statements of the answer the evidence does not state")
    reasoning: str = Field(description="Why the findings lead to the score")
    score: int = Field(ge=0, le=10)


Judge = Callable[[list], Verdict]


def gemini_judge(settings: Settings) -> Judge:
    model = gemini.chat_model(settings, model=settings.ragas_judge_model, temperature=JUDGE_TEMPERATURE)
    runnable = model.with_structured_output(Verdict, method="json_schema", include_raw=True)

    def run(messages: list) -> Verdict:
        reply = gemini.call(lambda: runnable.invoke(messages))
        gemini.record_message_usage(settings.ragas_judge_model, reply["raw"])
        if reply["parsed"] is None:
            raise ValueError("the judge reply did not match the verdict schema")
        return reply["parsed"]

    return run


def case_for(item: dict, outcome: TurnOutcome) -> str:
    """The material shown to the judge, as JSON so that document text cannot pose as a section of the prompt."""
    answer = outcome.answer
    return json.dumps(
        {
            "QUESTION": item.get("question") or " / ".join(item["turns"]),
            "REFERENCE": item["reference"],
            "EVIDENCE": {
                "documents": {f"C{i}": c["text"] for i, c in enumerate(outcome.retrieved, 1)},
                "tool_results": outcome.tool_data,
            },
            "ANSWER": answer.model_dump(
                include={"status", "answer", "missing_information", "refusal_reason", "needs_human_review"}
            )
            | {"suggested_codes": [c.code for c in answer.suggested_codes]},
        },
        indent=1,
    )


def evaluate_case(case: str, judge: Judge, samples: int, threshold: float = THRESHOLD) -> dict:
    """Score one case. A failed sample is dropped; with no sample left the score is missing, never zero."""
    messages = [("system", load_skill(JUDGE_SKILL).instructions), ("human", case)]
    verdicts, errors = [], []
    for _ in range(samples):
        try:
            verdicts.append(judge(messages))
        except Exception as exc:  # quota or schema failure must not lose the other results
            errors.append(f"{type(exc).__name__}: {str(exc)[:200]}")
    if not verdicts:
        return {"score": None, "passed": None, "samples": 0, "errors": errors}
    scores = [min(v.score, UNSUPPORTED_CAP) if v.unsupported_statements else v.score for v in verdicts]
    score = round(statistics.fmean(scores) / 10, 3)
    worst = verdicts[scores.index(min(scores))]
    return {
        "score": score,
        "passed": score >= threshold,
        "samples": len(scores),
        "spread": max(scores) - min(scores),
        "unsupported_statements": worst.unsupported_statements,
        "reasoning": worst.reasoning,
        "step_findings": worst.step_findings,
        "errors": errors,
    }


def report(results: list[dict], threshold: float) -> tuple[str, str]:
    measured = [r for r in results if r["score"] is not None]
    summary = (
        f"mean {statistics.fmean(r['score'] for r in measured):.3f}, "
        f"{sum(r['passed'] for r in measured)}/{len(measured)} at or above {threshold}"
        if measured
        else "not measured"
    )
    rows = [
        [
            r["id"],
            r["status"],
            "not measured" if r["score"] is None else r["score"],
            {True: "pass", False: "FAIL", None: "-"}[r["passed"]],
            len(r.get("unsupported_statements", [])),
        ]
        for r in results
    ]
    markdown = f"# G-Eval: audit readiness\n\n{summary}\n\n"
    markdown += table(["id", "status", "score", "result", "unsupported"], rows) + "\n"
    for r in measured:
        if not r["passed"]:
            markdown += f"\n## {r['id']}\n{r['reasoning']}\n"
            markdown += "".join(f"- unsupported: {s}\n" for s in r["unsupported_statements"])
    return summary, markdown


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-items", type=int)
    parser.add_argument("--prompt-version", choices=["v1", "v2", "v3"])
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--threshold", type=float, default=THRESHOLD)
    args = parser.parse_args()

    services = open_services()
    judge = gemini_judge(services.settings)
    results = []
    try:
        for item in golden_items(args.max_items):
            outcome, _ = await run_item(services, item, prompt_version=args.prompt_version)
            result = evaluate_case(case_for(item, outcome), judge, args.samples, args.threshold)
            results.append({"id": item["id"], "status": outcome.answer.status, **result})
            print(item["id"], result["score"])
    finally:
        services.store.close()
    summary, markdown = report(results, args.threshold)
    data = {
        "judge_model": services.settings.ragas_judge_model,
        "judge_prompt": JUDGE_SKILL,
        "samples": args.samples,
        "threshold": args.threshold,
        "prompt_version": args.prompt_version or services.settings.prompt_version,
        "summary": summary,
        "items": results,
    }
    print(summary)
    print(f"report: {write_report('geval', data, markdown)}")
    # Fails the run if anything was measured below the threshold, or nothing could be measured at all.
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
