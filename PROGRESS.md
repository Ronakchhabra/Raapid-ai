# Build progress

Checklist from `project.md` Part B. "Built" means implemented and passing offline tests; "live" checks need
`GEMINI_API_KEY`.

- [x] **P0** Scaffold and sample data
- [x] **P1** Ingestion, index, hybrid retrieval (built)
- [x] **P2** Agent core and `/api/query` (built)
- [x] **P3** Core checkpoint: passed live, core 10/10 (no `v-core` tag: later phases were already built)
- [x] **P4** Multimodal ingestion (live OCR and captions run)
- [x] **P5** PHI review, session memory, chat API
- [x] **P6** Web UI on shadcn/ui, with live streaming of steps and reasoning
- [x] **P7** Deterministic, RAGAS, G-Eval, ablation and v1/v2 runs done
- [ ] **P8** Documents, PDFs, zip and demo transcript done; **video pending**

Added on request: role-based access, an optional general-knowledge fallback, and a tunnel script. Later, also on request: tools over MCP, prompts as skills (answer v3), CSV upload and
text-to-SQL, and removal of unused files.

## Remaining

1. Record the video (`docs/VIDEO_SCRIPT.md`).
2. Send the repository or zip, the two PDFs and the video link.
