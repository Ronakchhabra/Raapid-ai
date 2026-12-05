"use client";

import { LogOut, Plus, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AccessGate, signOut } from "@/components/AccessGate";
import { LiveActivity } from "@/components/Activity";
import { CitationDrawer, PhiReviewDialog } from "@/components/Dialogs";
import { DocumentPanel } from "@/components/DocumentPanel";
import { MessageCard } from "@/components/MessageCard";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { endSession, endSessionOnLeave, ensureSession, forgetSession } from "@/lib/session";
import type { Citation, GroundedAnswer, Health, Interrupt, Me, PhiDecision, ProgressEvent } from "@/lib/types";

type Message = { role: "user"; text: string } | { role: "assistant"; answer: GroundedAnswer; activity: ProgressEvent[] };

const EXAMPLES = [
  "Does the endocrinology patient meet the Northwind CGM coverage criteria? Cite the criteria.",
  "On the monofilament foot exam, how many sites had absent sensation on the left foot?",
  "In the CHF/COPD discharge summary, what was the BNP at admission and at discharge?",
  "What is the recommended metformin dose for patients with an eGFR below 30?",
];

const BANNERS: Record<string, string> = {
  missing_key: "GEMINI_API_KEY is not set. Add it to .env and restart the API.",
  bad_model: "A configured Gemini model is not available for this key. Run `make check-models`.",
  unreachable: "Gemini could not be reached. Check the key and your network connection.",
};

export default function Home() {
  return <AccessGate>{(me) => <Chat me={me} />}</AccessGate>;
}

function Chat({ me }: { me: Me }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<{ session: string; interrupt: Interrupt } | null>(null);
  const [cited, setCited] = useState<Citation | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const [activity, setActivity] = useState<ProgressEvent[]>([]);
  const trace = useRef<ProgressEvent[]>([]); // the current turn, kept across a PHI pause

  useEffect(() => {
    api.health().then(setHealth).catch(() => setError("Cannot reach the API. Start it with `make api`."));
    return endSessionOnLeave();
  }, []);

  useEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would call as a cleanup.
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  const progress = (event: ProgressEvent) => {
    trace.current = [...trace.current, event];
    setActivity(trace.current);
  };

  const clearTrace = () => {
    trace.current = [];
    setActivity([]);
  };

  const receive = (session: string, reply: GroundedAnswer | Interrupt) => {
    if (reply.status === "interrupt") setPending({ session, interrupt: reply });
    else {
      const found = trace.current;
      setMessages((m) => [...m, { role: "assistant", answer: reply, activity: found }]);
    }
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  const send = (text: string) => {
    const question = text.trim();
    if (!question || busy || pending) return;
    setInput("");
    clearTrace();
    setMessages((m) => [...m, { role: "user", text: question }]);
    void run(async () => {
      const session = await ensureSession();
      try {
        receive(session, await api.chat(session, question, progress));
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 404) throw e;
        forgetSession(); // expired or the server restarted: start a fresh session once
        const fresh = await ensureSession();
        receive(fresh, await api.chat(fresh, question, progress));
      }
    });
  };

  const decide = (decision: PhiDecision) => {
    if (!pending) return;
    const { session, interrupt } = pending;
    setPending(null); // close the dialog so the progress is visible
    void run(async () => {
      try {
        receive(session, await api.resume(session, interrupt.turn_id, decision, progress));
      } catch (e) {
        clearTrace();
        throw e;
      }
    });
  };

  const reset = (startNew: boolean) =>
    void run(async () => {
      setMessages([]);
      setPending(null);
      setCited(null);
      await endSession();
      if (startNew) await ensureSession();
    });

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <aside className="flex max-h-[40dvh] shrink-0 flex-col gap-3 border-b p-4 md:max-h-none md:w-[280px] md:border-r md:border-b-0">
        <div>
          <h1 className="font-semibold text-primary">Grounded Clinical RAG</h1>
          <p className="text-xs text-muted-foreground">Synthetic data only</p>
        </div>
        <div className="flex gap-2">
          <Button type="button" className="flex-1" disabled={busy} onClick={() => reset(true)}>
            <Plus /> New session
          </Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => reset(false)}>
            <LogOut /> End session
          </Button>
        </div>
        {me.sign_in_required && (
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Signed in as <strong className="text-foreground">{me.role}</strong>
            </span>
            <Button type="button" variant="ghost" size="xs" onClick={signOut}>
              Change code
            </Button>
          </div>
        )}
        <DocumentPanel canUpload={me.permissions.includes("upload")} canDelete={me.permissions.includes("delete")} />
      </aside>

      <main className="flex min-h-0 flex-1 flex-col">
        {health && health.gemini !== "ok" && (
          <Alert variant="destructive" className="rounded-none border-x-0 border-t-0">
            <AlertDescription>{BANNERS[health.gemini]}</AlertDescription>
          </Alert>
        )}
        <div className="flex-1 overflow-y-auto p-4">
          <div className="mx-auto max-w-3xl space-y-4">
            {messages.length === 0 && (
              <div className="pt-10 text-center">
                <h2 className="text-lg font-semibold">Ask about the ingested documents</h2>
                <p className="text-sm text-muted-foreground">Answers cite their sources, or say that the documents do not contain them.</p>
                <div className="mt-4 grid gap-2 sm:grid-cols-2">
                  {EXAMPLES.map((example) => (
                    <Button key={example} type="button" variant="outline" className="h-auto justify-start p-3 text-left whitespace-normal" onClick={() => send(example)}>
                      {example}
                    </Button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) =>
              m.role === "user" ? (
                <p key={i} className="ml-auto w-fit max-w-[85%] rounded-xl bg-primary px-4 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
                  {m.text}
                </p>
              ) : (
                <MessageCard key={i} answer={m.answer} activity={m.activity} onCite={setCited} />
              ),
            )}
            {busy && <LiveActivity events={activity} />}
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <div ref={end} />
          </div>
        </div>
        <form
          className="border-t p-4"
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
        >
          <div className="mx-auto flex max-w-3xl gap-2">
            <Input
              aria-label="Question"
              placeholder="Ask a question…"
              maxLength={4000}
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
            <Button type="submit" disabled={busy || !input.trim()}>
              <Send /> Send
            </Button>
          </div>
        </form>
      </main>

      <CitationDrawer citation={cited} onClose={() => setCited(null)} />
      <PhiReviewDialog review={pending?.interrupt.review ?? null} busy={busy} onDecide={decide} />
    </div>
  );
}
