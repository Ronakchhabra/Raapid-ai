import { api } from "./api";

const KEY = "rag_session_id";

/** The session lives in sessionStorage, so a closed tab means a new session. */
export async function ensureSession(): Promise<string> {
  const existing = sessionStorage.getItem(KEY);
  if (existing) return existing;
  const { session_id } = await api.createSession();
  sessionStorage.setItem(KEY, session_id);
  return session_id;
}

export function forgetSession(): void {
  sessionStorage.removeItem(KEY);
}

export async function endSession(): Promise<void> {
  const id = sessionStorage.getItem(KEY);
  forgetSession();
  if (id) await api.endSession(id);
}

/** Tell the server to drop the session memory when the page goes away. */
export function endSessionOnLeave(): () => void {
  const handler = (event: PageTransitionEvent) => {
    const id = sessionStorage.getItem(KEY);
    if (!id || event.persisted) return;
    navigator.sendBeacon(`/api/session/${id}/end`);
    forgetSession();
  };
  window.addEventListener("pagehide", handler);
  return () => window.removeEventListener("pagehide", handler);
}
