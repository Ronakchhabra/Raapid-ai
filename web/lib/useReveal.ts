import { useEffect, useState } from "react";

const TICK_MS = 25;
const TICKS = 80; // any answer is fully shown after about two seconds

/** Type out an answer that has already passed verification. Returns the visible part and whether it is complete. */
export function useReveal(text: string, animate: boolean): [string, boolean] {
  const [length, setLength] = useState(() =>
    animate && !window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : text.length,
  );
  const done = length >= text.length;

  useEffect(() => {
    if (done) return;
    const step = Math.max(3, Math.ceil(text.length / TICKS));
    const timer = setInterval(() => setLength((n) => n + step), TICK_MS);
    return () => clearInterval(timer);
  }, [done, text]);

  if (done) return [text, true];
  // Hold back a citation marker until it is whole, so "[C" never flashes on screen.
  return [text.slice(0, length).replace(/\[[^\]]*$/, ""), false];
}
