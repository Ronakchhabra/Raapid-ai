// Mirrors app/schemas on the server.

export type AnswerStatus = "answered" | "partial" | "refused" | "needs_review" | "cancelled";
export type Level = "low" | "medium" | "high";
export type PhiDecision = "redact" | "proceed" | "cancel";

export interface Citation {
  id: string;
  chunk_id: string;
  doc_id: string;
  doc_name: string;
  page: number | null;
  sheet: string | null;
  section: string;
  modality: string;
  snippet: string;
  image_url: string | null;
}

export interface GroundedAnswer {
  status: AnswerStatus;
  answer: string;
  citations: Citation[];
  images: { citation_id: string; image_url: string; caption: string }[];
  tool_calls: { tool: string; status: string; latency_ms: number; result_summary: string }[];
  suggested_codes: { code: string; description: string; evidence_citation_ids: string[] }[];
  confidence: { score: number; level: Level; reasons: string[] };
  missing_information: string[];
  refusal_reason: string | null;
  general_answer: string | null; // unverified, not from the documents
  needs_human_review: boolean;
  review_reasons: string[];
  phi: { detected: boolean; entity_types: string[]; action: string };
  meta: { latency_ms: Record<string, number>; tokens_in: number; tokens_out: number; est_cost_usd: number | null; trace_id: string };
}

export interface Interrupt {
  status: "interrupt";
  turn_id: string;
  review: { entities: { type: string; score: number }[]; redacted_preview: string };
}

export type Permission = "ask" | "upload" | "delete";

export interface Me {
  role: "viewer" | "editor" | "admin";
  permissions: Permission[];
  sign_in_required: boolean;
}

export interface ProgressEvent {
  type: "step" | "thought";
  text: string;
}

export interface DocumentRecord {
  doc_id: string;
  name: string;
  status: string;
  counts: Record<string, number>;
  warnings: string[];
  error: string | null;
}

export interface Health {
  status: "ok" | "degraded";
  gemini: "ok" | "missing_key" | "bad_model" | "unreachable";
  missing_models: string[];
  docs: number;
  chunks: number;
  read_only: boolean;
}
