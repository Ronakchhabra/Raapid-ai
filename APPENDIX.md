# Appendix: supporting notes and evaluation results

This is the index to everything that supports the submission: the evaluation results, the notes that explain them,
and the files to open to check them. All data is synthetic.

## Start here

| If you want to... | Open |
|---|---|
| See how the system was tested, what the metrics mean, and what the results show | [evals/EVALUATION_REPORT.md](evals/EVALUATION_REPORT.md) |
| Look at the raw numbers of any run (readable `.md`, full per-question `.json`) | [evals/results/](evals/results/) |
| See the 14 test questions with their reference answers | [evals/golden_set.json](evals/golden_set.json) |
| Read the exact prompts used for answering, judging and SQL | [app/skills/](app/skills/) |
| Understand how the system works and how a question flows | [README.md](README.md) |
| Re-run everything | [Section 11 of the evaluation report](evals/EVALUATION_REPORT.md#11-how-to-reproduce) |

## Results at a glance

Real Gemini API, 14 synthetic questions, final code. One run each, so small differences are not significant.

| Check | Result |
|---|---|
| Offline tests (no API key) | 194 pass |
| Deterministic gate (status, citations, tools, codes) | core 10 of 10, all 14 of 14 |
| Retrieval, hybrid + rerank | hit@6 0.909, MRR 0.864 |
| RAGAS | context recall 0.955, precision 0.800, faithfulness 0.957, answer relevancy 0.861 |
| RAGAS correctness | answer 0.752, factual 0.522 (low and uneven; see the report) |
| Refusals | 3 of 3 correct |
| Custom G-Eval "audit readiness" | mean 0.950, 13 of 14 pass |
| Latency per question | median about 20 to 27 s, 95th percentile about 44 to 49 s |
| Cost per question | about $0.013 to $0.015 |

## What the evaluation shows, and what it does not

**It shows** that on this set the pipeline cites the right sources, calls the required tools, refuses when the
documents are silent, resists a prompt-injection attempt, and pauses for a person on possible patient information.

**It does not show** accuracy on real clinical documents. The set is small and synthetic, no human coder scored any
answer, and the confidence score is a heuristic. The report states these limits and the other gaps openly.

Three findings the report is open about, because they are not flattering:

1. **The newer prompt version did not score better** than the earlier one on RAGAS correctness, G-Eval, latency or
   cost. The cause is not isolated.
2. **The reranker lowered retrieval quality** on this small corpus (MRR 0.864 against 1.000 for hybrid alone), so it
   is a candidate to drop.
3. **The one G-Eval failure** is a refusal we believe is correct. The judge was not changed to hide it.

## The custom metric

**G-Eval "audit readiness"** is a metric written for this project. It asks whether an answer would survive a
documentation audit as written, using five fixed steps: support, exactness, traceability, completeness and
calibration. The report includes a control test: when one answer was corrupted by hand (a changed number, an added
unsupported sentence, a wrong refusal), the judge failed it each time. Method and limits are in
[section 9 of the report](evals/EVALUATION_REPORT.md#9-custom-metric-g-eval-audit-readiness).

## Related deliverables

These are sent with the submission, outside the repository: the one-to-two page architecture note (PDF), the Task 2
written answers (PDF), and the demo video.
