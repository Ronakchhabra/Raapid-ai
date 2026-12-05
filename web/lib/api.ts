import type { DocumentRecord, GroundedAnswer, Health, Interrupt, Me, PhiDecision, ProgressEvent } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function open(path: string, init?: RequestInit): Promise<Response> {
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
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await open(path, init);
  return response.status === 204 ? (undefined as T) : response.json();
}

type OnProgress = (event: ProgressEvent) => void;

/** Read one chat turn: progress lines as they arrive, then the single verified result. */
async function stream<T>(path: string, init: RequestInit, onProgress: OnProgress): Promise<T> {
  const reader = (await open(path, init)).body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read().catch(() => {
      throw new ApiError("The connection was lost while answering.", 0);
    });
    if (done) throw new ApiError("The server stopped before sending an answer.", 0);
    const lines = (buffer + value).split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines.filter(Boolean)) {
      const event = JSON.parse(line);
      if (event.type === "result") return event.data as T;
      if (event.type === "error") throw new ApiError(event.detail, event.status);
      if (event.type === "step" || event.type === "thought") onProgress(event);
    }
  }
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => request<Health>("/health"),
  me: () => request<Me>("/me"),
  createSession: () => request<{ session_id: string }>("/session", { method: "POST" }),
  endSession: (id: string) => request<void>(`/session/${id}`, { method: "DELETE" }),
  chat: (session_id: string, message: string, onProgress: OnProgress) =>
    stream<GroundedAnswer | Interrupt>("/chat/stream", json({ session_id, message }), onProgress),
  resume: (session_id: string, turn_id: string, decision: PhiDecision, onProgress: OnProgress) =>
    stream<GroundedAnswer>("/chat/resume/stream", json({ session_id, turn_id, decision }), onProgress),
  documents: () => request<DocumentRecord[]>("/documents"),
  upload: (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<{ name: string; error: string | null }[]>("/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
};
