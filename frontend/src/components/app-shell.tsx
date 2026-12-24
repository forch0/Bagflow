"use client";

import { Suspense, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useEventStream } from "@/lib/use-event-stream";
import { useLiveBus } from "@/lib/live";
import { useGlobalHotkeys } from "@/lib/hotkeys";
import { StatusBar } from "@/components/status-bar";
import { NavRail } from "@/components/nav-rail";
import { CommandPalette, KeyHelp } from "@/components/command-palette";

function Pills() {
  const { pills, dismiss } = useLiveBus();
  if (!pills.length) return null;
  return (
    <div className="pointer-events-none fixed left-1/2 top-12 z-50 flex -translate-x-1/2 flex-col items-center gap-1.5">
      {pills.map((p) => (
        <button
          key={p.id}
          onClick={() => dismiss(p.id)}
          className="pointer-events-auto rounded-full border border-[var(--medium)]/40 bg-[var(--panel)] px-3 py-1 text-xs font-medium text-[var(--medium)] shadow-lg hover:bg-[var(--hover)]"
        >
          {p.href ? <Link href={p.href}>{p.label} ↓</Link> : p.label}
        </button>
      ))}
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  const router = useRouter();
  const [palette, setPalette] = useState(false);
  const [help, setHelp] = useState(false);
  useEventStream();
  useGlobalHotkeys({ togglePalette: () => setPalette((v) => !v), toggleHelp: () => setHelp((v) => !v) });

  useEffect(() => {
    if (!loading && !me) router.replace("/login");
  }, [loading, me, router]);

  // Children render in every branch — the redirect above ejects unauthenticated
  // users; gated APIs 401 while it fires (no data leaks into the DOM).
  return (
    <div className="flex min-h-screen flex-col">
      <StatusBar />
      <div className="flex flex-1">
        {/* usePathname bails to browser render during prerender — needs Suspense */}
        <Suspense fallback={<div className="w-12 border-r border-[var(--border)] bg-[var(--panel)]" />}>
          <NavRail />
        </Suspense>
        <main className="flex-1 overflow-auto">{children}</main>
      </div>
      <Pills />
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <KeyHelp open={help} onClose={() => setHelp(false)} />
    </div>
  );
}
