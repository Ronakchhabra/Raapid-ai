"use client";

import { Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useDropzone } from "react-dropzone";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { DocumentRecord } from "@/lib/types";

const POLL_MS = 1500;
const DONE = ["ready", "ready_with_warnings", "failed"];
const PILL: Record<string, string> = {
  ready: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300",
  ready_with_warnings: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  failed: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300",
};
const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

export function DocumentPanel({ canUpload, canDelete }: { canUpload: boolean; canDelete: boolean }) {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bumped to refresh at once

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      let delay = POLL_MS * 6; // idle: still notice the start-up ingestion of the samples
      try {
        const list = await api.documents();
        if (!active) return;
        setDocuments(list);
        if (list.some((d) => !DONE.includes(d.status))) delay = POLL_MS;
      } catch {
        delay = POLL_MS * 3;
      }
      if (active) timer = setTimeout(poll, delay);
    };
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [version]);

  const onDrop = useCallback(async (files: File[]) => {
    if (files.length === 0) return;
    setError(null);
    try {
      const results = await api.upload(files);
      setError(results.filter((r) => r.error).map((r) => `${r.name}: ${r.error}`).join(" ") || null);
    } catch (e) {
      setError(message(e));
    }
    setVersion((v) => v + 1);
  }, []);

  const remove = async (id: string) => {
    try {
      await api.deleteDocument(id);
    } catch (e) {
      setError(message(e));
    }
    setVersion((v) => v + 1);
  };

  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop });

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-3">
      {!canUpload ? (
        <p className="text-xs text-muted-foreground">You can ask questions. Uploading needs an editor or admin code.</p>
      ) : (
      <div {...getRootProps()} className={`cursor-pointer rounded-xl border-2 border-dashed p-4 text-center text-sm ${isDragActive ? "border-primary bg-primary/10" : "border-border"}`}>
        <input {...getInputProps({ accept: ".pdf,.docx,.xlsx,.csv,.pptx,.txt,.md" })} />
        <Upload className="mx-auto mb-1 size-5 text-primary" />
        Drop files or click to upload
        <p className="text-xs text-muted-foreground">PDF, DOCX, XLSX, CSV, PPTX, TXT, MD</p>
      </div>
      )}
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto">
        {documents.map((doc) => (
          <li key={doc.doc_id}>
            <Card size="sm">
              <CardContent className="space-y-1 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <span className="font-medium break-all">{doc.name}</span>
                  {canDelete && (
                    <Button type="button" variant="ghost" size="icon-xs" aria-label={`Delete ${doc.name}`} onClick={() => remove(doc.doc_id)}>
                      <Trash2 />
                    </Button>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="secondary" className={PILL[doc.status] ?? "animate-pulse"}>
                    {doc.status.replaceAll("_", " ")}
                  </Badge>
                  {doc.counts.chunks !== undefined && <span className="text-muted-foreground">{doc.counts.chunks} chunks</span>}
                </div>
                {[doc.error, ...doc.warnings].filter(Boolean).map((note) => (
                  <p key={note} className="text-amber-700 dark:text-amber-400">{note}</p>
                ))}
              </CardContent>
            </Card>
          </li>
        ))}
        {documents.length === 0 && <li className="text-xs text-muted-foreground">No documents yet.</li>}
      </ul>
    </section>
  );
}
