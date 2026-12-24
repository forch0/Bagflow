"use client";

import { useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

export interface Action {
  id: string;
  label: string;
  hint?: string;
  section: string;
}

interface Props {
  open: boolean;
  onClose: () => void;
}

export function CommandPalette({ open, onClose }: Props) {
  if (!open) return null;
  return <PaletteInner onClose={onClose} />;
}

function PaletteInner({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const { can, me } = useAuth();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const actions = useMemo<Action[]>(() => {
    const isAdmin = can("admin:manage") || me?.roles.some((r) => r.role === "ADMIN");
    return [
      { id: "nav-ops", label: "Overview", section: "Go to", hint: "g o" },
      { id: "nav-queue", label: "Recovery queue", section: "Go to", hint: "g q" },
      { id: "nav-flights", label: "Flights", section: "Go to", hint: "g f" },
      { id: "nav-analytics", label: "Analytics", section: "Go to", hint: "g a" },
      { id: "nav-health", label: "Integration health", section: "Go to", hint: "g h" },
      { id: "nav-wallboard", label: "Wallboard (kiosk mode)", section: "Go to" },
      ...(isAdmin ? [{ id: "nav-admin", label: "Admin", section: "Go to" }] : []),
      { id: "q-open", label: "Queue · open (unacknowledged)", section: "Queue presets" },
      { id: "q-critical", label: "Queue · critical risk only", section: "Queue presets" },
      { id: "q-mine", label: "Queue · assigned to me", section: "Queue presets" },
      { id: "q-overdue", label: "Queue · overdue milestones", section: "Queue presets" },
    ];
  }, [can, me]);

  const results = useMemo(() => {
    const q = query.toLowerCase().trim();
    if (!q) return actions;
    return actions.filter((a) => a.label.toLowerCase().includes(q) || a.section.toLowerCase().includes(q));
  }, [actions, query]);

  const active = Math.min(cursor, Math.max(0, results.length - 1));

  const run = (id: string) => {
    const routes: Record<string, string> = {
      "nav-ops": "/home", "nav-queue": "/queue", "nav-flights": "/flights",
      "nav-analytics": "/analytics", "nav-health": "/health", "nav-admin": "/admin",
      "nav-wallboard": "/wallboard",
      "q-open": "/queue?status=OPEN", "q-critical": "/queue?status=OPEN&priority=CRITICAL",
      "q-mine": "/queue?mine=true", "q-overdue": "/queue?overdue=true",
    };
    onClose();
    if (routes[id]) router.push(routes[id]);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[15vh]" onClick={onClose}>
      <div className="absolute inset-0 bg-black/60" />
      <div
        className="relative w-full max-w-md overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--panel)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.min(c + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
          if (e.key === "Enter" && results[active]) { e.preventDefault(); run(results[active].id); }
          if (e.key === "Escape") onClose();
        }}
      >
        <input
          ref={inputRef}
          value={query}
          onChange={(e) => { setQuery(e.target.value); setCursor(0); }}
          autoFocus
          placeholder="Type a command or search…"
          className="w-full border-b border-[var(--border)] bg-transparent px-3 py-2.5 text-sm outline-none placeholder:text-[var(--muted)]"
        />
        <div className="max-h-72 overflow-auto py-1">
          {results.map((a, i) => (
            <button
              key={a.id}
              onMouseEnter={() => setCursor(i)}
              onClick={() => run(a.id)}
              className={`flex w-full items-center px-3 py-1.5 text-left text-xs ${i === active ? "bg-[var(--hover)]" : ""}`}
            >
              <span className="w-24 shrink-0 text-[10px] uppercase tracking-wide text-[var(--muted)]">{a.section}</span>
              <span className="flex-1">{a.label}</span>
              {a.hint && <span className="font-mono text-[10px] text-[var(--muted)]">{a.hint}</span>}
            </button>
          ))}
          {results.length === 0 && <p className="px-3 py-4 text-center text-xs text-[var(--muted)]">no matches</p>}
        </div>
        <div className="flex gap-3 border-t border-[var(--border)] px-3 py-1.5 font-mono text-[10px] text-[var(--muted)]">
          <span>↑↓ navigate</span><span>↵ select</span><span>esc close</span>
        </div>
      </div>
    </div>
  );
}

export function KeyHelp({ open, onClose }: Props) {
  if (!open) return null;
  const groups: [string, [string, string][]][] = [
    ["Global", [["⌘K", "command palette"], ["?", "this help"], ["esc", "close dialog"], ["g o", "overview"], ["g q", "queue"], ["g f", "flights"], ["g a", "analytics"], ["g h", "health"]]],
    ["Queue", [["j / k", "next / prev case"], ["↵", "open case"], ["x", "select row"]]],
    ["Live", [["pills", "new data flashes top-center"], ["●", "SSE status in status bar"]]],
  ];
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center" onClick={onClose}>
      <div className="absolute inset-0 bg-black/60" />
      <div className="relative w-full max-w-sm rounded-lg border border-[var(--border)] bg-[var(--panel)] p-4 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="mb-3 text-xs font-semibold tracking-wide text-[var(--muted)]">KEYBOARD SHORTCUTS</h2>
        {groups.map(([name, keys]) => (
          <div key={name} className="mb-3">
            <div className="mb-1 text-[10px] uppercase tracking-wide text-[var(--medium)]">{name}</div>
            {keys.map(([k, d]) => (
              <div key={k} className="flex items-center py-0.5 text-xs">
                <kbd className="w-16 shrink-0 rounded border border-[var(--border)] bg-[var(--bg)] px-1.5 py-0.5 text-center font-mono text-[10px]">{k}</kbd>
                <span className="text-[var(--muted)]">{d}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
