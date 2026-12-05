# RAAPID AI: Task 2 written answers

References are to the Task 1 build. It has been run live on a small synthetic set.

## 1. Debug it

The writer model returns `LLMDraft` JSON whose `answer_markdown` carries markers such as `[C1]`, found by the regex `\[(C\d+(?:\s*,\s*C\d+)*)\]`. **A real bug found during this build:** the validator checked that every marker *the regex found* pointed at a retrieved chunk. An answer containing `[C1]` and a hallucinated `[C7-C9]` passed, because the second marker never matched and so was never checked. A reviewer would have seen an authoritative-looking citation to nothing. **Detection:** a test with a valid and a malformed marker together; in production, count bracketed `C<number>` tokens that survive into final answers and alert above zero. **Immediate fix:** a second, deliberately loose pattern finds anything that looks like a citation; whatever the strict pattern cannot parse becomes a validation error, which triggers the repair loop and, if repair fails, a `needs_review` reply built only from verified claims. **Design flaw:** structured data (references) was encoded in free text and validated by allow-listing what the parser understood. Unparsed input must be an error, not invisible. The stronger design is to have the model return the answer as a list of sentences, each with a `citation_ids` array, and let the server render the markers.

The related failures are handled the same way: truncated JSON or a missing field produces a `ValidationError`, captured with the raw reply (`include_raw=True`), repaired at most twice, then downgraded. An unexpected extra field is currently ignored by Pydantic; setting `extra="forbid"` would surface model drift earlier at the price of more repair calls.

## 2. RAG vs long-context vs fine-tuning for HCC coding

- **RAG** for knowledge that changes and must be cited: coding guidelines, CMS-HCC model versions (V24 to V28), payer policies. Updating is re-indexing, and each suggestion points at evidence, which RADV defence needs. Its weakness is recall: a missed chunk is a missed condition.
- **Long context** for one patient's chart when completeness matters more than cost: MEAT evidence is often spread across visits, and contradictions (resolved vs active) need the whole record. Use it while the chart fits, and still require quoted evidence.
- **Fine-tuning** for stable behaviour rather than facts: extracting condition mentions with negation and assertion status, or ranking candidate codes, once there are thousands of adjudicated coder decisions. It does not make answers current or citable.

In practice: retrieval or full-chart reading finds evidence, a small tuned model proposes candidates, rules and the code tables validate them, and a coder decides. **What shifts it:** higher volume favours fine-tuning a cheap model (training cost spreads out); a stricter recall target favours long context or per-section exhaustive passes over top-k retrieval; frequent rule changes favour RAG; enough labelled disagreements justify tuning on exactly those cases.

## 3. Cost and latency estimate

Workflow: 50,000 chart summaries a month, about 2,000 input and (assumed) 400 output tokens, `gemini-3.8-flash`, one LLM call, with the tool call made by code. Tokens: **100 M input, 20 M output** a month. List prices per 1 M tokens from Google's pricing page, read 2026-12-05:

| Option | Input / output price | Monthly |
|---|---|---|
| Flash, until 2026-12-31 | $0.75 / $3.75 | 100 x 0.75 + 20 x 3.75 = **$150** |
| Flash, from 2027-01-01 | $1.50 / $7.50 | **$300** |
| Flash Batch, until 2026-12-31 (from 2027) | $0.375 / $1.875 | **$75** ($150) |
| `gemini-3.5-flash-lite` standard (Batch) | $0.30 / $2.50 | **$80** ($40) |

Caveats that move the number: thinking tokens bill as output (800 extra per document adds $75 at 2026 rates). If the model itself requests the tool, there are two calls: about 207.5 M input and 22.5 M output, roughly **$240**. Embedding 100 M tokens once with `gemini-embedding-001` adds about $15.

**Latency:** for this summary workflow it is an assumption (a few seconds per Flash call, under a second for a local tool); it was not measured. 50,000 a month is about 70 an hour, so a concurrency of 4 is ample if each takes under 200 s. The Task 1 question-answering loop, which makes several calls and reranks on a laptop CPU, measured p50 26.8 s and p95 49.3 s, at about $0.015 a question.

**Single highest-leverage change: the Batch API.** It halves both prices with the same model and prompt, so accuracy is unaffected; chart summarisation is not interactive. The cost is turnaround in hours and asynchronous job handling. Routing easy documents to Flash-Lite saves more but must first pass the evaluation set.

## 4. Failure-mode audit

Architecture: PHI guard, contextualize, a tool-calling agent loop, evidence grade, schema-constrained generation, a code verifier with repair, and server-side assembly of the reply (LangGraph).

| Failure mode | Engineering control (built) | Still to add |
|---|---|---|
| **Evidence missed or misread**, e.g. a handwritten dose OCRed wrongly or never retrieved | Hybrid retrieval and rerank; refusal when nothing passes the threshold; OCR confidence carried to the citation and forced human review when low | Human check of low-confidence pages at ingestion; recall monitoring per document type |
| **Plausible but unsupported claim or code** | Verifier for labels, quotes and codes; repair; unverified claims dropped; coder acceptance required for every code | Sentence-level entailment check, since uncited sentences and misused real quotes can still pass |
| **Dependency failure**: 429, 5xx, a hanging tool | Exponential backoff (3 attempts), then HTTP 503 with `Retry-After`; per-tool timeouts returning structured errors; iteration cap; failed tools force review | Circuit breaker, queue with dead-letter handling, per-tenant rate limits |

## 5. Evaluating suggested HCC codes without an exact answer key

1. **Adjudicated gold set:** two coders label charts independently and a third resolves disagreement. Each code is marked required, acceptable or wrong, so defensible alternatives are not penalised. Coder agreement is the realistic ceiling.
2. **Code-level metrics:** precision and recall, partial credit within a code family but not across HCC groups, weighted by risk impact; reported by condition category.
3. **Hallucination rate:** share of suggested codes with no evidence span that a coder agrees documents the condition with MEAT. Split into fabricated evidence (checked by code) and real evidence that does not support the code (needs a human or judge).
4. **Judges, calibrated:** an LLM judge with fixed steps (this build's G-Eval "audit readiness" metric, plus RAGAS faithfulness) scales review, but is trusted only after its agreement with coders is measured, and re-measured when the judge model changes.
5. **Asymmetry and production:** track unsupported codes (overcoding, audit exposure) separately from missed codes (lost revenue); sample accepted and rejected suggestions weekly; gate every prompt or model change on the gold set.

## 6. Deployment call

**As-is: no, not with real data.** It has only shared role codes instead of user identities, uses the consumer Gemini API, keeps state in one process, and has been evaluated only on 14 synthetic questions.

For a team trial tomorrow on synthetic data only: one container for API and web on a private VM or Cloud Run instance pinned to a single instance, behind an identity-aware proxy for access control; the key in a secret manager; JSON logs with trace IDs to the platform's logging, content logging off; alerts on error rate, latency, refusal rate and daily spend; rollback by redeploying the previous image tag, with prompts and model IDs versioned alongside it.

Before real users or real data: a BAA-covered model endpoint (Vertex AI) and data-residency review; SSO, role-based access and tenant isolation; encryption, retention and deletion rules; audit logs; de-identification of retrieved context, not only of questions; a Qdrant server, ingestion queue and persistent sessions; a coder review queue; the live evaluation gate in CI; a security review; and a shadow pilot where suggestions are compared with coders' decisions without affecting any submission.
