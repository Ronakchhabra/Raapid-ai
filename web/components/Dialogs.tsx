"use client";

import { ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Citation, Interrupt, PhiDecision } from "@/lib/types";

function locationOf(citation: Citation): string | null {
  if (citation.sheet) return `sheet ${citation.sheet}`;
  if (citation.page) return `${citation.doc_name.endsWith(".pptx") ? "slide" : "page"} ${citation.page}`;
  return null;
}

export function CitationDrawer({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  return (
    <Sheet open={citation !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="overflow-y-auto">
        {citation && (
          <>
            <SheetHeader>
              <SheetTitle className="pr-10 break-all">
                {citation.id} · {citation.doc_name}
              </SheetTitle>
              <SheetDescription>
                {[locationOf(citation), citation.section, citation.modality].filter(Boolean).join(" · ")}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-3 px-4 pb-4">
              {citation.image_url && (
                // eslint-disable-next-line @next/next/no-img-element -- served by the API
                <img src={citation.image_url} alt={citation.snippet} className="w-full rounded-lg bg-white" />
              )}
              <pre className="font-sans text-sm whitespace-pre-wrap">{citation.snippet}</pre>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

interface PhiProps {
  review: Interrupt["review"] | null;
  busy: boolean;
  onDecide: (decision: PhiDecision) => void;
}

export function PhiReviewDialog({ review, busy, onDecide }: PhiProps) {
  return (
    // Closing the dialog any other way counts as Cancel: nothing is sent without an explicit choice.
    <Dialog open={review !== null} onOpenChange={(open) => !open && !busy && onDecide("cancel")}>
      <DialogContent showCloseButton={false} className="sm:max-w-lg">
        {review && (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <ShieldAlert className="size-5 text-amber-600" />
                Possible patient information detected
              </DialogTitle>
              <DialogDescription>
                Found: {[...new Set(review.entities.map((e) => e.type))].join(", ")}. Nothing has been sent to the model yet.
              </DialogDescription>
            </DialogHeader>
            <p className="rounded-lg bg-muted p-3 text-sm">{review.redacted_preview}</p>
            <p className="text-xs text-muted-foreground">Redacting can stop the search from finding a record by name or MRN.</p>
            <DialogFooter>
              <Button variant="ghost" disabled={busy} onClick={() => onDecide("cancel")}>
                Cancel
              </Button>
              <Button variant="outline" disabled={busy} onClick={() => onDecide("proceed")}>
                Send as is
              </Button>
              <Button autoFocus disabled={busy} onClick={() => onDecide("redact")}>
                Redact and continue
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
