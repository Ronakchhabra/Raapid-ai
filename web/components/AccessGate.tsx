"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";

// Used when the role cannot be fetched (API down): the page explains the failure; the server enforces roles anyway.
const UNKNOWN: Me = { role: "viewer", permissions: ["ask"], sign_in_required: false };

function setCode(value: string, maxAge?: number) {
  // A cookie, so that image requests carry the code too.
  const secure = location.protocol === "https:" ? "; Secure" : "";
  const age = maxAge === undefined ? "" : `; Max-Age=${maxAge}`;
  document.cookie = `access_code=${encodeURIComponent(value)}; Path=/; SameSite=Strict${secure}${age}`;
}

export function signOut() {
  setCode("", 0);
  location.reload();
}

/** Ask for an access code when the deployment requires one, and hand the caller's role to the page. */
export function AccessGate({ children }: { children: (me: Me) => React.ReactNode }) {
  const [me, setMe] = useState<Me | "checking" | "locked">("checking");
  const [code, setInput] = useState("");
  const [wrong, setWrong] = useState(false);

  const check = () =>
    api
      .me()
      .then(setMe)
      .catch((e) => setMe(e instanceof ApiError && e.status === 401 ? "locked" : UNKNOWN));

  useEffect(() => {
    void check();
  }, []);

  if (me === "checking") return <p className="p-6 text-sm text-muted-foreground">Connecting… the first visit can take a minute.</p>;
  if (me !== "locked") return children(me);

  return (
    <form
      className="mx-auto flex h-dvh max-w-sm flex-col justify-center gap-3 p-6"
      onSubmit={(e) => {
        e.preventDefault();
        setCode(code.trim());
        void check().then(() => setWrong(true));
      }}
    >
      <h1 className="font-semibold text-primary">Grounded Clinical RAG</h1>
      <p className="text-sm text-muted-foreground">Synthetic data only. Enter your access code; it decides what you may do.</p>
      <Input aria-label="Access code" type="password" autoFocus value={code} onChange={(e) => setInput(e.target.value)} />
      {wrong && <p role="alert" className="text-sm text-destructive">That code was not accepted.</p>}
      <Button type="submit" disabled={!code.trim()}>
        Continue
      </Button>
    </form>
  );
}
