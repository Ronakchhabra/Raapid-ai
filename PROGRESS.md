# Build progress

Checklist from `project.md` Part B. A phase is ticked only when its checks and `make test` pass.

- [x] **P0** Scaffold + sample data: project runs, health endpoint, sample docs and eval set generated
- [ ] **P1** Text ingestion + index + hybrid retrieval (needs `GEMINI_API_KEY` for its checks)
- [ ] **P2** Agent core: LangGraph, tools, schema JSON, repair, refusal, confidence, `/api/query`
- [ ] **P3** Deterministic eval = **core checkpoint**, tag `v-core`
- [ ] **P4** Multimodal: Gemini OCR, image captions + citations, XLSX, PPTX
- [ ] **P5** PHI human-in-the-loop, session memory, chat API
- [ ] **P6** Next.js UI (needs Node 20+; this machine has 18.13)
- [ ] **P7** RAGAS, ablation, prompt v1 vs v2
- [ ] **P8** Documentation, Task 2, video script, PDFs, zip
