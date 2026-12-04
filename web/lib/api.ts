import type { DocumentRecord, GroundedAnswer, Health, Interrupt, PhiDecision } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError("Cannot reach the server.", 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}). Is the API running?`;
    throw new ApiError(detail, response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => request<Health>("/health"),
  createSession: () => request<{ session_id: string }>("/session", { method: "POST" }),
  endSession: (id: string) => request<void>(`/session/${id}`, { method: "DELETE" }),
  chat: (session_id: string, message: string) => request<GroundedAnswer | Interrupt>("/chat", json({ session_id, message })),
  resume: (session_id: string, turn_id: string, decision: PhiDecision) =>
    request<GroundedAnswer>("/chat/resume", json({ session_id, turn_id, decision })),
  documents: () => request<DocumentRecord[]>("/documents"),
  upload: (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<{ name: string; error: string | null }[]>("/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
};
