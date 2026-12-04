# Build progress

Checklist from `project.md` Part B. "Built" means implemented and passing offline tests; "live" checks need
`GEMINI_API_KEY`.

- [x] **P0** Scaffold and sample data
- [x] **P1** Ingestion, index, hybrid retrieval (built)
- [x] **P2** Agent core and `/api/query` (built)
- [ ] **P3** Core checkpoint: runner built; **live pass (8/10 core) and `v-core` tag pending**
- [x] **P4** Multimodal ingestion (built; live OCR and captions unverified)
- [x] **P5** PHI review, session memory, chat API (built)
- [x] **P6** Web UI on shadcn/ui (built; browser run with a scripted model)
- [ ] **P7** RAGAS, G-Eval, ablation runners built; **results pending**
- [ ] **P8** Documents, PDFs and zip done; **demo transcript and video pending**

## Remaining, in order

1. Put `GEMINI_API_KEY` in `.env`.
2. `make check-models`, `make test-live`.
3. `make eval` (tune `RERANK_MIN_SCORE` if needed), then `git tag v-core`.
4. `make ragas`, `make geval`, `make ablation`, prompt v1 vs v2; fill `docs/EVAL_REPORT.md` and `docs/PROMPTS.md`.
5. `make demo`; update latency and cost figures; `make pdfs`.
6. Record the video; `make package`.
