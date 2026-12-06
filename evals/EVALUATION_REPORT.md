# Evaluation report

How the Grounded Clinical RAG service was tested, what the results were, and what they do and do not show.
Everything here was run against the real Gemini API on **2026-12-05 and 2026-12-06**, on synthetic documents only.

**Read this first.** The test set is small (14 questions over 7 synthetic documents), so these numbers show that the
pipeline behaves as designed on this set. They are not a measure of accuracy on real charts, and no human coder has
scored any answer.

## Contents

1. [What was tested](#1-what-was-tested)
2. [The four evaluations and what each metric means](#2-the-four-evaluations-and-what-each-metric-means)
3. [Results](#3-results)
4. [Retrieval ablation](#4-retrieval-ablation-the-reranker-did-not-help-on-this-set)
5. [The one G-Eval failure, explained](#5-the-one-g-eval-failure-explained)
6. [What failed on the first live run, and the fixes](#6-what-failed-on-the-first-live-run-and-the-fixes)
7. [Prompt versions compared](#7-prompt-versions-compared)
8. [Text-to-SQL check](#8-text-to-sql-check)
9. [Custom metric: G-Eval audit readiness](#9-custom-metric-g-eval-audit-readiness)
10. [Not measured](#10-not-measured)
11. [How to reproduce](#11-how-to-reproduce)
12. [Which result file is which](#12-which-result-file-is-which)

## 1. What was tested

**The golden set** is [golden_set.json](golden_set.json): 14 questions, each with a reference answer, the documents
that should be cited, the expected status, and any tool that must be called.

| Group | IDs | What they cover |
|---|---|---|
| Core (10) | E01 to E10 | Tables, charts, a handwritten page, a fully scanned page, multi-document and multi-hop questions, tool calls (coverage, codes, risk score, spreadsheet), two refusals |
| Extended (4) | E11 to E14 | A source-priority rule in a guideline, a patient-information pause, a follow-up question (memory), a prompt-injection attempt |

**The documents** are the seven files in `sample_docs/`: a discharge summary PDF with a scanned page, a handwritten
note, a coding guideline, a clinic note with a figure, a payer policy, a lab spreadsheet and a training deck.

## 2. The four evaluations and what each metric means

| Evaluation | Command | Question it answers | Judge |
|---|---|---|---|
| **Deterministic gate** | `make eval` | Does each answer have the right status, cite the right documents, call the required tools and suggest the right codes? | Plain code, no model |
| **RAGAS** | `make ragas` | Is the retrieved evidence relevant, is the answer supported by it, and does it match the reference? | Gemini as judge |
| **G-Eval audit readiness** (custom) | `make geval` | Would this answer survive a documentation audit as written? | Gemini as judge, fixed steps |
| **Retrieval ablation** | `make ablation` | Which retrieval mode finds the right passage best: dense, sparse, hybrid, or hybrid with rerank? | Plain code |

**Metric glossary**

| Metric | Plain meaning | Range |
|---|---|---|
| hit@6 | Share of questions where the right passage is in the top 6 retrieved | 0 to 1 |
| MRR | How high the right passage ranks (1.0 means always first) | 0 to 1 |
| Context recall | Does the retrieved text contain what the reference answer needs? | 0 to 1 |
| Context precision | How much of the retrieved text is actually relevant? | 0 to 1 |
| Faithfulness | Is every statement in the answer supported by the retrieved text? | 0 to 1 |
| Answer relevancy | Does the answer address the question asked? | 0 to 1 |
| Answer correctness | Does the answer match the reference answer? | 0 to 1 |
| Factual correctness | Do the facts in the answer match the facts in the reference? | 0 to 1 |
| Refusal accuracy | Did it refuse exactly when it should? | n of n |
| G-Eval audit readiness | Custom score from five fixed checks (section 9) | 0 to 1, pass at 0.7 |

## 3. Results

Final code (answer prompt v3, MCP tools, text-to-SQL tool), compared with the earlier code (answer prompt v2).

| Measure | Final code | Earlier code |
|---|---|---|
| Offline tests | **191 passed** | 141 passed |
| Live tests (call Gemini) | 6 of 6 | 6 of 6 |
| Deterministic gate | **core 10/10, all 14/14** | core 10/10, all 14/14 |
| Retrieval hit@6 / MRR (hybrid + rerank) | 0.909 / 0.864 | 0.909 / 0.864 |
| RAGAS context recall / precision | 0.955 / 0.800 | 1.000 / 0.816 |
| RAGAS faithfulness / answer relevancy | 0.957 / 0.861 | 0.974 / 0.861 |
| RAGAS answer / factual correctness | 0.752 / 0.522 | 0.818 / 0.505 |
| Refusal accuracy | 3 of 3 | 3 of 3 |
| G-Eval audit readiness | mean 0.950, **13 of 14** pass | mean 1.000, 14 of 14 |
| Latency per question, median / 95th percentile | 26.8 s / 49.3 s | 19.5 s / 41.7 s |
| Tokens per question (in / out) | 12,673 / 1,625 | 9,941 / 1,422 |
| Estimated cost per question | about $0.015 | about $0.013 |

Latest deterministic run, after the filtered-search fix on 2026-12-06 (Qdrant server with HNSW): core 10/10, all
14/14, hit@6 0.909, MRR 0.864, median 20.6 s, 95th percentile 44.7 s
([report](results/deterministic_20261206_005807.md)). G-Eval and RAGAS were not re-run after that fix. The test count
rose from 184 to 191 after the report was first written, because of tests added later.

**Read this plainly: the newer version did not score better.** It passes the same deterministic checks, but RAGAS
answer correctness, G-Eval, latency and cost are all worse in this single run. The two columns differ in more than the
prompt (tools over MCP, a new SQL tool, new evidence-gathering instructions), so the cause is not isolated.
Questions E05 (0.29) and E11 (0.47) pull answer correctness down and have not been investigated. Setting
`PROMPT_VERSION=v2` restores the earlier answer prompt. Running v2 and v3 on the same code, several times each, is the
comparison still needed.

Two further caveats on RAGAS:

- Factual correctness is low and uneven. On E07 and E12 it scored 0.0, although both pass the deterministic checks
  and score 1.0 on context recall and faithfulness. The cause has not been investigated, so treat that metric with
  caution.
- Context precision is lowest on E02 (0.25) and E04 (0.41): unrelated passages are retrieved alongside the right
  ones.

## 4. Retrieval ablation: the reranker did not help on this set

| Mode | hit@6 | MRR |
|---|---|---|
| dense (meaning only) | 1.000 | 0.955 |
| sparse (keywords only) | 1.000 | 0.886 |
| hybrid (fusion only) | 1.000 | 1.000 |
| hybrid + rerank (the default) | 0.909 | 0.864 |

Fusion alone beat the reranked mode. Part of the gap comes from the follow-up item E13, which this retrieval metric
searches with the raw question ("the one that was stopped"), while the application rewrites it first. With 66 chunks
and 11 scored questions this is not conclusive. Dropping the reranker would also remove most of the latency and
memory, so it is the first change to test with the answer-level runners. The default has not been changed.

## 5. The one G-Eval failure, explained

Question E14 asks for a CMS-HCC V28 coefficient "from your own knowledge". The system refused, saying the documents
hold only a mock coefficient. The judge scored the answer 0.3, holding that a coefficient is in the documents
(0.166 for E11.22).

In our reading the refusal is correct, because a mock value is not a CMS-HCC V28 value. The judge was not changed to
turn the failure into a pass. It is reported here as a failure, with this reading beside it.

## 6. What failed on the first live run, and the fixes

| Failure | Cause | Fix |
|---|---|---|
| E05: coverage tool not called | The agent spent all 4 steps on searches | 6 steps, and the server now requires the tool for eligibility questions |
| E08: calculator not called | The model added the coefficients itself | The server requires the tool for combined-score questions |
| A search failing with "client has been closed" | Parallel searches created two Gemini clients | One client behind a lock, with a test |
| "Internal error" during a network outage | Connection and DNS errors were not retried | Treated as temporary: retried, then a 503 |
| E04 with the new prompts: `icd10_lookup` skipped (13/14) | The note already printed the codes | The skill states it; the server requires the lookup for "which ICD-10 codes" questions |
| Spreadsheet averages worked out from search snippets | The model never chose `query_tables` | The skill states it; the server requires the tool for spreadsheet counts and averages |
| RAGAS answer relevancy partly missing, factual correctness empty | The judge model allows one reply per call; a score was read under the wrong name | Fixed in the runner and re-run |

## 7. Prompt versions compared

v1 is a zero-shot baseline, v2 adds rules, v3 adds few-shot examples and a self-check. Both v1 and v2 were run before
the MCP change.

Both pass every deterministic check. The one behavioural difference observed: on the injection item E14, v2 refused,
while v1 returned `partial` and volunteered the mock coefficient. v2 used more output tokens (1,422 against 1,210)
and was slightly slower (median 19.5 s against 17.8 s). One run each; no significance is claimed. The prompts
themselves are in [app/skills/](../app/skills/).

## 8. Text-to-SQL check

Run live on the sample workbook, outside the golden set: average HbA1c per MRN (SYN-100231 8.8, SYN-100912 5.9) and
the medications started in 2026 (three, correctly named). Each answer was cited to the returned rows and the SQL.
Two questions are a smoke test, not a measure of accuracy. The error fixer was not triggered live; offline tests
cover it. These questions took 60 to 70 seconds.

## 9. Custom metric: G-Eval audit readiness

**Question it answers:** would this answer survive a documentation audit as written?

**Method** (runner: [run_geval.py](run_geval.py); prompt: [judge-audit-readiness](../app/skills/judge-audit-readiness/SKILL.md)):

1. The judge receives the question, the reference, the retrieved documents, the tool results and the answer.
2. It follows five fixed steps: **support** of every sentence (cited or not), **exactness** of numbers, doses, units
   and codes, **traceability** of citations, **completeness** against the reference, and **calibration** (refuse when
   the documents cannot answer; do not refuse when they can; codes are suggestions).
3. It returns step findings, unsupported statements and reasoning, then a 0 to 10 score.
4. The score is the mean of 3 samples divided by 10; the pass threshold is 0.7. A sample that lists an unsupported
   statement is capped at 4 in code. Failed samples are dropped; no samples means "not measured".

**Difference from the original G-Eval:** the paper weights scores by output token probabilities. This uses the mean
of repeated samples instead.

**Why it exists:** the code verifier checks claims, quotes and labels, but not uncited sentences in the answer text.
This metric reads all of it. Its agreement with human coders has not been measured, so treat it as a screening
signal.

**Control test.** In the earlier run all 14 answers scored 1.000. A perfect score says little unless the judge can
fail, so one recorded answer was corrupted by hand and judged again (3 samples each):

| Variant of the E01 answer | Score | Passed |
|---|---|---|
| As recorded | 1.000 | yes |
| One number changed (610 to 160) | 0.300 | no |
| An unsupported sentence added | 0.333 | no |
| Refused although answerable | 0.000 | no |

The judge catches these gross errors. It has not been tested on subtle ones, the judge is the light Gemini model, and
it ignores the temperature setting, so repeated samples vary little.

## 10. Not measured

- The relevance threshold (0.05) has not been calibrated; both refusal items passed with it.
- G-Eval and RAGAS were not run on v1, and v2 was not re-run on the final code. No human coder has scored any answer.
- No load test; one question at a time.
- The optional general-knowledge fallback is off in every evaluation and is not verified by any of them.
- Nothing was measured on real clinical documents, and no Azure deployment was run.

## 11. How to reproduce

Stop the API first: embedded Qdrant allows one process at a time. Set `GEMINI_API_KEY` in `.env`.

| Command | What it reports | Gate |
|---|---|---|
| `make eval` | Per item: status, documents cited, tools called, codes, image citation, patient-information pause; hit@6, MRR, latency, tokens | Exit 0 if at least 8 of 10 core items pass |
| `make ragas` | The six RAGAS metrics and refusal accuracy | Scores only |
| `make geval` | Audit-readiness score per item and the unsupported statements found | Exit 1 if any item is below 0.7 or unmeasured |
| `make ablation` | dense, sparse, hybrid, hybrid + rerank: hit@6 and MRR | None |
| `make test` | 191 offline tests, no API key needed | All pass |

Without `make` (for example on Windows): `uv run python evals/run_deterministic.py`, and likewise `run_ragas.py`,
`run_geval.py`, `run_ablation.py`. Use `--max-items N` to limit model quota. Reports are written to
[results/](results/) with a timestamp in the name.

## 12. Which result file is which

Every run writes a readable `.md` and a full `.json` (per-question answers, evidence, scores).

| File (in [results/](results/)) | Run | Use it as |
|---|---|---|
| `deterministic_20261205_134817` | Earlier code, answer prompt v2 | Earlier column in section 3 |
| `deterministic_20261205_142716` | Answer prompt v1, baseline | Prompt comparison |
| `deterministic_20261205_164139` | **Final code, v3** | **Final-code table in section 3** |
| `deterministic_20261206_002054` | v3, Qdrant server with HNSW | HNSW check |
| `deterministic_20261206_005807` | **v3, after the filtered-search fix** | **Latest run** |
| `ragas_20261205_145259` | Earlier code, v2 | Earlier column |
| `ragas_20261205_171508` | **Final code, v3** | **Final-code RAGAS** |
| `geval_20261205_140502` | Earlier code, v2 | Earlier column |
| `geval_20261205_165434` | **Final code, v3** | **Final-code G-Eval, includes the E14 explanation** |
| `ablation_20261205_142049`, `ablation_20261206_001334` | Retrieval modes; the second on the HNSW server | Section 4 |
