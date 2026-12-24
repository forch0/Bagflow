"use client";

import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";

const GO_MAP: Record<string, string> = {
  o: "/home", q: "/queue", f: "/flights", a: "/analytics", h: "/health",
};

export function useGlobalHotkeys(opts: { togglePalette: () => void; toggleHelp: () => void }) {
  const router = useRouter();
  const gPending = useRef(false);
  const ref = useRef(opts);
  useEffect(() => {
    ref.current = opts;
  });

  useEffect(() => {
    const { togglePalette, toggleHelp } = { togglePalette: () => ref.current.togglePalette(), toggleHelp: () => ref.current.toggleHelp() };
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      const typing = target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable;

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        togglePalette();
        return;
      }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;

      if (e.key === "?") { e.preventDefault(); toggleHelp(); return; }

      if (gPending.current) {
        gPending.current = false;
        const dest = GO_MAP[e.key.toLowerCase()];
        if (dest) { e.preventDefault(); router.push(dest); }
        return;
      }
      if (e.key.toLowerCase() === "g") {
        gPending.current = true;
        setTimeout(() => (gPending.current = false), 800);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);
}
