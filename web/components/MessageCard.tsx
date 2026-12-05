"use client";

import { ChevronDown, ShieldAlert, Wrench } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { PastActivity } from "@/components/Activity";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import type { Citation, GroundedAnswer, ProgressEvent } from "@/lib/types";
import { useReveal } from "@/lib/useReveal";

const STATUS_STYLE: Record<string, string> = {
  answered: "bg-teal-100 text-teal-800 dark:bg-teal-950 dark:text-teal-300",
  partial: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  refused: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  needs_review: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300",
  cancelled: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};
const LEVEL_STYLE = {
  high: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  low: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300",
};


/** Turn [C1] and [C1, C2] markers into links that render as chips. */
function linkCitations(text: string): string {
  return text.replace(/\[(C\d+(?:\s*,\s*C\d+)*)\]/g, (_, group: string) =>
    group
      .split(",")
      .map((label) => `[${label.trim()}](#cite-${label.trim()})`)
      .join(" "),
  );
}

interface Props {
  answer: GroundedAnswer;
  activity: ProgressEvent[];
  onCite: (citation: Citation) => void;
}

export function MessageCard({ answer, activity, onCite }: Props) {
  const [text, complete] = useReveal(answer.answer, true);
  const citation = (id: string) => answer.citations.find((c) => c.id === id);

  const chip = (id: string) => {
    const found = citation(id);
    return (
      <Button
        key={id}
        type="button"
        size="xs"
        disabled={!found}
        onClick={() => found && onCite(found)}
        title={found?.doc_name}
        className="mx-0.5 h-5 px-1.5 align-baseline"
      >
        {id}
      </Button>
    );
  };

  return (
    <Card>
      <CardContent className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge className={STATUS_STYLE[answer.status]}>{answer.status.replace("_", " ")}</Badge>
        {answer.status !== "cancelled" && (
          <Badge className={LEVEL_STYLE[answer.confidence.level]}>
            {answer.confidence.level} confidence · {answer.confidence.score.toFixed(2)}
          </Badge>
        )}
        {answer.needs_human_review && (
          <Badge variant="destructive">
            <ShieldAlert />
            human review
          </Badge>
        )}
        {[...new Set(answer.tool_calls.map((t) => t.tool))].map((tool) => (
          <Badge key={tool} variant="outline" className={tool === "general_knowledge" ? "border-amber-500 text-amber-700 dark:text-amber-300" : undefined}>
            <Wrench />
            {tool}
          </Badge>
        ))}
      </div>

      <div className="markdown text-sm leading-6">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) =>
              href?.startsWith("#cite-") ? (
                chip(href.slice("#cite-".length))
              ) : (
                // Links from model output are shown as text: they are not trusted.
                <span>{children}</span>
              ),
            img: () => null,
          }}
        >
          {linkCitations(text)}
        </ReactMarkdown>
      </div>

      {complete && answer.refusal_reason && <p className="text-sm text-muted-foreground">{answer.refusal_reason}</p>}

      {complete && answer.general_answer && (
        <div role="note" className="space-y-1 rounded-lg border border-amber-400 bg-amber-50 p-3 dark:border-amber-700 dark:bg-amber-950/40">
          <p className="flex items-center gap-1 text-xs font-semibold text-amber-800 dark:text-amber-300">
            <ShieldAlert className="size-3.5" />
            Not from your documents: general knowledge from the model, unverified
          </p>
          <div className="markdown text-sm leading-6">
            <ReactMarkdown components={{ a: ({ children }) => <span>{children}</span>, img: () => null }}>{answer.general_answer}</ReactMarkdown>
          </div>
        </div>
      )}

      {complete && answer.images.length > 0 && (
        <div className="flex flex-wrap gap-3">
          {answer.images.map((image) => (
            <a key={image.citation_id} href={image.image_url} target="_blank" rel="noreferrer" title="Open full size">
              {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, not optimised by Next */}
              <img src={image.image_url} alt={image.caption} className="h-28 rounded-lg border border-slate-200 bg-white dark:border-slate-700" />
              <span className="text-xs text-muted-foreground">{image.citation_id}</span>
            </a>
          ))}
        </div>
      )}

      {complete && answer.suggested_codes.length > 0 && (
        <div className="rounded-lg border border-amber-300 p-3 text-sm dark:border-amber-800">
          <p className="font-medium">Suggested codes (a certified coder must accept them)</p>
          <ul className="mt-1 space-y-1">
            {answer.suggested_codes.map((code) => (
              <li key={code.code}>
                <code className="font-semibold">{code.code}</code> {code.description} {code.evidence_citation_ids.map(chip)}
              </li>
            ))}
          </ul>
        </div>
      )}

      <PastActivity events={activity} />

      <Collapsible>
        <CollapsibleTrigger asChild>
          <Button type="button" variant="ghost" size="xs" className="group text-muted-foreground">
            <ChevronDown className="transition group-data-[state=open]:rotate-180" />
            Details
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent className="space-y-2 pt-2 text-xs text-muted-foreground">
          <List title="Missing information" items={answer.missing_information} />
          <List title="Review reasons" items={answer.review_reasons} />
          <List title="Confidence" items={answer.confidence.reasons} />
          <List title="Tool calls" items={answer.tool_calls.map((t) => `${t.tool}: ${t.status}, ${t.result_summary} (${Math.round(t.latency_ms)} ms)`)} />
          {answer.phi.detected && <p>PHI detected: {answer.phi.entity_types.join(", ")} ({answer.phi.action})</p>}
          <p>
            {((answer.meta.latency_ms.total ?? 0) / 1000).toFixed(1)} s · {answer.meta.tokens_in} tokens in, {answer.meta.tokens_out} out
            {answer.meta.est_cost_usd !== null && ` · $${answer.meta.est_cost_usd.toFixed(5)}`} · trace {answer.meta.trace_id}
          </p>
        </CollapsibleContent>
      </Collapsible>
      </CardContent>
    </Card>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="list-disc pl-5">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
