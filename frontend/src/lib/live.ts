"use client";

import { create } from "zustand";

export type LiveState = "connecting" | "live" | "reconnecting" | "offline";

export interface LivePill {
  id: string;
  kind: string;
  label: string;
  href?: string;
}

interface LiveBus {
  state: LiveState;
  pills: LivePill[];
  lastEventAt: number | null;
  setState: (s: LiveState) => void;
  push: (kind: string, label: string, href?: string) => void;
  dismiss: (id: string) => void;
}

export const useLiveBus = create<LiveBus>((set) => ({
  state: "connecting",
  pills: [],
  lastEventAt: null,
  setState: (state) => set({ state }),
  push: (kind, label, href) =>
    set((s) => ({
      lastEventAt: Date.now(),
      // Coalesce pills of the same kind+href — "3 new cases" grows, not spams.
      pills: (() => {
        const existing = s.pills.find((p) => p.kind === kind && p.href === href);
        if (existing) {
          const n = parseInt(existing.label) || 1;
          return s.pills.map((p) =>
            p === existing ? { ...p, label: label.replace(/^\d+/, String(n + 1)) } : p,
          );
        }
        return [...s.pills, { id: `p-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, kind, label, href }];
      })(),
    })),
  dismiss: (id) => set((s) => ({ pills: s.pills.filter((p) => p.id !== id) })),
}));
