"use client";

import { useEffect, useState } from "react";
import { useLiveBus } from "@/lib/live";
import { useAuth } from "@/lib/auth";

const STATE_STYLE: Record<string, { dot: string; label: string }> = {
  live: { dot: "bg-emerald-400", label: "LIVE" },
  connecting: { dot: "bg-amber-400 animate-pulse", label: "CONNECTING" },
  reconnecting: { dot: "bg-amber-400 animate-pulse", label: "RECONNECTING" },
  offline: { dot: "bg-red-500", label: "OFFLINE" },
};

export function StatusBar({ critical = 0 }: { critical?: number }) {
  const { state } = useLiveBus();
  const { me } = useAuth();
  // null until first client tick — `new Date()` in render is a prerender-blocker
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);

  const s = STATE_STYLE[state] ?? STATE_STYLE.offline;
  const scope = me?.roles?.[0]?.scope_area ?? me?.roles?.[0]?.scope_station_id?.slice(0, 8) ?? "—";

  return (
    <header className="flex h-9 items-center gap-4 border-b border-[var(--border)] bg-[var(--panel)] px-4 text-xs">
      <span className="font-semibold tracking-wide">BagFlow</span>
      <span className="flex items-center gap-1.5">
        <span className={`h-2 w-2 rounded-full ${s.dot}`} />
        {s.label}
      </span>
      <span className="text-[var(--muted)]">{scope}</span>
      {critical > 0 && (
        <span className="rounded bg-[var(--critical)]/15 px-1.5 py-0.5 font-medium text-[var(--critical)]">
          {critical} critical
        </span>
      )}
      <span className="ml-auto font-mono tabular text-[var(--muted)]">
        {now ? `${now.toISOString().slice(11, 19)} UTC` : "—:—:— UTC"}
      </span>
    </header>
  );
}
