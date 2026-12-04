# Evaluation report

**Status: the live evaluations have not been run.** No `GEMINI_API_KEY` was available during the build, so no
pass rate, RAGAS score, G-Eval score, ablation figure or live latency exists yet. Nothing below is estimated.

## Golden set

`evals/golden_set.json`: 10 core items (E01-E10: tables, charts, OCR pages, multi-document, tools, two refusals)
and 4 extended (radiology source rule, PHI interrupt, multi-turn memory, prompt injection).

## How to run

| Command | What it reports | Gate |
|---|---|---|
| `make eval` | Per item: status, expected documents cited, tools called, codes, image citation, PHI interrupt; hit@6, MRR, p50/p95 latency, tokens | Exit 0 if at least 8/10 core pass |
| `make ragas` | Context recall and precision, answer relevancy, faithfulness, answer and factual correctness; refusal accuracy | Scores only |
| `make geval` | Custom audit-readiness score per item and the unsupported statements found | Exit 1 if any item is below 0.7 or unmeasured |
| `make ablation` | dense, sparse, hybrid, hybrid+rerank: hit@6 and MRR (`--ragas` adds context metrics) | None |

On Windows without `make`: `uv run python evals/run_deterministic.py` (and `run_ragas.py`, `run_geval.py`,
`run_ablation.py`). Reports are written to `evals/results/`. `--max-items N` limits quota use.

## Custom metric: G-Eval "audit readiness"

**Question it answers:** would this answer survive a documentation audit as written?

**Method** (`evals/run_geval.py`, prompt `app/prompts/v1_geval_judge.md`):

1. The judge receives the question, reference, retrieved documents, tool results and the answer as JSON.
2. It follows five fixed steps: support of every sentence (cited or not), exactness of numbers, doses, units
   and codes, traceability of citations, completeness against the reference, and calibration (refuse when the
   corpus cannot answer; do not refuse when it can; codes are suggestions).
3. It returns step findings, unsupported statements and reasoning, then a 0-10 score.
4. The score is the mean of 3 samples divided by 10; the pass threshold is 0.7. A sample that lists an
   unsupported statement is capped at 4 in code. Failed samples are dropped; no samples means "not measured".

**Difference from the original G-Eval:** the paper weights scores by output token probabilities; this uses the
mean of repeated samples instead.

**Why it exists:** the code verifier checks claims, quotes and labels but not uncited sentences in the answer
text. This metric reads all of it. Its agreement with human coders has not been measured, so treat it as a
screening signal.

## What has been measured (offline, no API)

| Check | Result |
|---|---|
| `make test` | 114 passed, 6 live tests deselected |
| Lint (`ruff`; `eslint` and `tsc` for the web app) | clean |
| `next build` | succeeds |
| Ingestion of the 7 samples with stand-in OCR and captions | 66 chunks; 3 OCR pages; 6 captioned images |
| Real BM25 + reranker over that index, stand-in dense vectors | 6-12 s per query on CPU. Top scores: CGM 0.999, BNP 0.610, insulin pump 0.888, metformin 0.179 |

The last row shows that a score threshold alone will not refuse the near-miss questions (metformin 0.179 and
insulin pump 0.888 both exceed 0.05); those refusals depend on the answer prompt and must be confirmed live.

## Results (to be filled from the first live run)

| Run | Result |
|---|---|
| Deterministic, core | not measured |
| hit@6 / MRR | not measured |
| RAGAS means | not measured |
| G-Eval mean and pass count | not measured |
| Ablation | not measured |
| Latency p50 / p95, tokens per query | not measured |
| `RERANK_MIN_SCORE` calibration | not done (0.05) |
