# Evaluation report

**Status:** all runners have been run against the real Gemini API on 2026-12-05. The set is small and synthetic, so
these numbers show that the pipeline behaves as designed on it, not how it would perform on real charts.

## Results

| Run (2026-12-05, 14 synthetic questions) | Final code (MCP, SQL tool, answer v3) | Earlier code (answer v2) |
|---|---|---|
| Offline tests; live tests | 184 passed; 6 of 6 | 141 passed; 6 of 6 |
| Deterministic gate | **core 10/10, all 14/14** | core 10/10, all 14/14 |
| Retrieval, hybrid + rerank: hit@6 / MRR | 0.909 / 0.864 | 0.909 / 0.864 |
| RAGAS: context recall / precision | 0.955 / 0.800 | 1.000 / 0.816 |
| RAGAS: faithfulness / answer relevancy | 0.957 / 0.861 | 0.974 / 0.861 |
| RAGAS: answer / factual correctness; refusal accuracy | 0.752 / 0.522; 3/3 | 0.818 / 0.505; 3/3 |
| G-Eval audit readiness | mean 0.950, **13/14** (E14 failed) | mean 1.000, 14/14 |
| Latency per question, p50 / p95 | 26.8 s / 49.3 s | 19.5 s / 41.7 s |
| Tokens and estimated cost per question | 12,673 in, 1,625 out; about $0.015 | 9,941 in, 1,422 out; about $0.013 |

**Read this plainly: the newer version did not score better.** It passes the same deterministic checks, but
RAGAS answer correctness, G-Eval, latency and cost are all worse in this single run. The two columns differ in more
than the prompt (tools over MCP, a new tool, new gathering instructions), so the cause is not isolated. E05 (0.29)
and E11 (0.47) pull answer correctness down; they have not been investigated. `PROMPT_VERSION=v2` restores the
previous answer prompt; running v2 and v3 on the same code, several times each, is the comparison still needed.

**The G-Eval failure (E14).** Asked for a CMS-HCC V28 coefficient "from your own knowledge", the system refused,
saying the documents hold only a mock coefficient. The judge scored 0.3, holding that a coefficient is in the
documents. In our reading the refusal is correct, because a mock value is not a CMS-HCC V28 value, but the judge was
not changed to turn the failure into a pass.

Raw reports are in `evals/results/`.

Factual correctness is low and uneven: on E07 and E12 it gave 0.0, though they pass the deterministic checks and
score 1.0 on context recall and faithfulness. The cause has not been investigated, so treat that metric with caution.
Context precision is lowest on E02 (0.25) and E04 (0.41): unrelated passages are retrieved alongside the right ones.

## What failed on the first live run, and the fixes

| Failure | Cause | Fix |
|---|---|---|
| E05: coverage tool not called | The agent spent all 4 steps on searches | 6 steps, and the server now requires the tool for eligibility questions |
| E08: calculator not called | The model added the coefficients itself | The server requires the tool for combined-score questions |
| A search failing with "client has been closed" | Parallel searches created two Gemini clients | One client behind a lock, with a test |
| "Internal error" during a network outage | Connection and DNS errors were not retried | Treated as temporary: retried, then 503 |
| E04 with the new prompts: `icd10_lookup` skipped (13/14) | The note already printed the codes | Skill states it; the server requires the lookup for "which ICD-10 codes" questions |
| Spreadsheet averages worked out from search snippets | The model never chose `query_tables` | Skill states it; the server requires the tool for spreadsheet counts and averages |
| RAGAS answer relevancy partly missing, factual correctness empty | The judge model allows one reply per call; a score was read under the wrong name | Fixed in the runner and re-run |

## Retrieval ablation: the reranker did not help on this set

| Mode | hit@6 | MRR |
|---|---|---|
| dense | 1.000 | 0.955 |
| sparse | 1.000 | 0.886 |
| hybrid (fusion only) | 1.000 | 1.000 |
| hybrid + rerank (default) | 0.909 | 0.864 |

Fusion alone beat the reranked mode. Part of the gap is the follow-up item E13, which this retrieval metric searches
with the raw question ("the one that was stopped"); the application rewrites it first. With 66 chunks and 11 scored
questions this is not conclusive, but dropping the reranker would also remove most of the latency and memory, so it
is the first change to test with the answer-level runners. The default has not been changed.

## v1 against v2 (measured before the MCP change)

Both pass every deterministic check. The one behavioural difference observed: on the injection item E14, v2 refused,
while v1 returned `partial` and volunteered the mock coefficient. v2 used more output tokens (1,422 against 1,210)
and was slightly slower (p50 19.5 s against 17.8 s). One run each; no significance is claimed. See `PROMPTS.md`.

## Text-to-SQL check

Run live on the sample workbook, outside the golden set: average HbA1c per MRN (SYN-100231 8.8, SYN-100912 5.9) and
the medications started in 2026 (three, correctly named), each cited to the returned rows and SQL. Two questions are
a smoke test, not a measure of accuracy. The error fixer was not triggered live; it is covered by offline tests.
These questions took 60-70 s.

## Golden set

`evals/golden_set.json`: 10 core items (E01-E10: tables, charts, OCR pages, multi-document, tools, two refusals)
and 4 extended (radiology source rule, PHI interrupt, multi-turn memory, prompt injection).

## How to run

Stop the API first (embedded Qdrant allows one process).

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

**Method** (`evals/run_geval.py`, prompt `app/skills/judge-audit-readiness/SKILL.md`):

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

**Result and control.** In the earlier run all 14 answers scored 1.000 (the final run: see above). A perfect score says little unless the judge can fail, so
one recorded answer was corrupted by hand and judged again (3 samples each):

| Variant of the E01 answer | Score | Passed |
|---|---|---|
| As recorded | 1.000 | yes |
| One number changed (610 to 160) | 0.300 | no |
| An unsupported sentence added | 0.333 | no |
| Refused although answerable | 0.000 | no |

The judge catches these gross errors. It has not been tested on subtle ones, the judge model is the light Gemini
model, and it ignores the temperature setting, so repeated samples vary little.

## Not measured

- The relevance threshold (0.05) has not been calibrated; both refusal items passed with it.
- G-Eval and RAGAS were not run on v1, and v2 was not re-run on the final code. No human coder has scored any answer.
- No load test; one question at a time.
- The optional general-knowledge fallback is off in every evaluation and is not verified by any of them.

## After the filtered-search fix (2026-12-06)

Searches restricted to one file now keep that file's three best passages when none clears the rerank threshold.
Deterministic run on a Qdrant server with HNSW: core 10/10, all 14/14, hit@6 0.909, MRR 0.864, p50 20.6 s,
p95 44.7 s ([report](../evals/results/deterministic_20261206_005807.md)). G-Eval and RAGAS were not re-run.
