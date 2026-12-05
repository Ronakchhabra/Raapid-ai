"use client";

import { Brain, Check, ChevronDown, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import type { ProgressEvent } from "@/lib/types";

/** The turn while it runs: what the pipeline is doing and what the model is thinking. */
export function LiveActivity({ events }: { events: ProgressEvent[] }) {
  const [seconds, setSeconds] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [events]);

  return (
    <Card>
      <CardContent className="space-y-2">
        <p role="status" className="flex items-center gap-2 text-sm font-medium">
          <Loader2 className="size-4 animate-spin text-primary" />
          Working on it
          <span className="font-normal text-muted-foreground">{seconds} s</span>
        </p>
        <div ref={box} className="max-h-72 overflow-y-auto">
          <Trace events={events} />
        </div>
      </CardContent>
    </Card>
  );
}

/** The same trace, folded away under a finished answer. */
export function PastActivity({ events }: { events: ProgressEvent[] }) {
  if (events.length === 0) return null;
  return (
    <Collapsible>
      <CollapsibleTrigger asChild>
        <Button type="button" variant="ghost" size="xs" className="group text-muted-foreground">
          <ChevronDown className="transition group-data-[state=open]:rotate-180" />
          How this answer was found
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent className="pt-2">
        <Trace events={events} />
      </CollapsibleContent>
    </Collapsible>
  );
}

function Trace({ events }: { events: ProgressEvent[] }) {
  return (
    <ol className="space-y-1.5 text-xs text-muted-foreground">
      {events.map((event, i) =>
        event.type === "step" ? (
          <li key={i} className="flex gap-2">
            <Check className="mt-0.5 size-3 shrink-0 text-primary" />
            <span>{event.text}</span>
          </li>
        ) : (
          <li key={i} className="ml-1 border-l-2 pl-3">
            <p className="flex items-center gap-1 font-medium">
              <Brain className="size-3" /> Model reasoning, not checked against the sources
            </p>
            <div className="markdown italic">
              <ReactMarkdown components={{ a: ({ children }) => <span>{children}</span>, img: () => null }}>{event.text}</ReactMarkdown>
            </div>
          </li>
        ),
      )}
    </ol>
  );
}
