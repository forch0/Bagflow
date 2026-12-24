"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { countdown, rel } from "@/lib/format";
import { useLiveBus } from "@/lib/live";
import { useEventStream } from "@/lib/use-event-stream";
import { useStations } from "@/lib/stations";
import type { CaseRow, Page } from "@/lib/types";
import { PriorityChip } from "@/components/ops";

const PRIO_COLOR: Record<string, string> = {
  CRITICAL: "var(--critical)", HIGH: "var(--high)", MEDIUM: "var(--medium)", LOW: "var(--low)",
};

export default function WallboardPage() {
  const router = useRouter();
  const { me, loading } = useAuth();
  useEventStream();
  const { state } = useLiveBus();
  const { code } = useStations();

  useEffect(() => {
    if (!loading && !me) router.replace("/login?next=/wallboard");
  }, [loading, me, router]);

  const { data } = useQuery({
    queryKey: ["cases", "wallboard"],
    queryFn: () => get<Page<CaseRow>>("/recovery-cases?limit=50&sort=priority"),
    refetchInterval: 20_000,
    enabled: !!me,
  });

  if (loading || !me) {
    return <div className="flex min-h-screen items-center justify-center font-mono text-sm text-[var(--muted)]">Connecting…</div>;
  }

  const rows = data?.items ?? [];
  const critical = rows.filter((c) => c.priority === "CRITICAL").length;
  const overdue = rows.filter((c) => countdown(c.review_deadline_at).overdue).length;
  const unack = rows.filter((c) => c.status === "OPEN").length;

  return (
    <div className="min-h-screen bg-[var(--bg)] p-6">
      <header className="mb-6 flex items-end justify-between">
        <div>
          <div className="font-mono text-3xl font-bold tracking-tight">BAG<span className="text-[var(--medium)]">FLOW</span></div>
          <div className="font-mono text-xs text-[var(--muted)]">transfer recovery · wallboard</div>
        </div>
        <div className="flex gap-6 font-mono tabular">
          <Stat label="cases" value={rows.length} />
          <Stat label="critical" value={critical} tone={critical ? "var(--critical)" : undefined} />
          <Stat label="unacked" value={unack} tone={unack ? "var(--high)" : undefined} />
          <Stat label="overdue" value={overdue} tone={overdue ? "var(--high)" : undefined} />
        </div>
        <div className="flex items-center gap-2 font-mono text-xs text-[var(--muted)]">
          <span className={`h-2.5 w-2.5 rounded-full ${state === "live" ? "bg-emerald-400" : "bg-amber-400 animate-pulse"}`} />
          {state.toUpperCase()}
        </div>
      </header>

      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-[var(--border)] text-left font-mono text-[11px] uppercase tracking-wider text-[var(--muted)]">
            {["#", "Bag", "Case", "Priority", "T-cutoff", "Journey", "Station", "Status", "Age"].map((h) => (
              <th key={h} className="px-3 py-2 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((c, i) => {
            const cd = countdown(c.review_deadline_at);
            const hot = cd.overdue || cd.minutes <= 15;
            return (
              <tr key={c.id} className={`border-b border-[var(--border)]/50 ${i % 2 ? "bg-[var(--panel)]/40" : ""}`}>
                <td className="px-3 py-3 font-mono text-lg text-[var(--muted)] tabular">{String(i + 1).padStart(2, "0")}</td>
                <td className="px-3 py-3 font-mono text-xl font-semibold">{c.bag_tag_reference ?? "—"}</td>
                <td className="px-3 py-3 font-mono text-lg text-[var(--muted)]">{c.case_number}</td>
                <td className="px-3 py-3">
                  <span className="rounded px-2 py-1 font-mono text-sm font-bold" style={{ color: PRIO_COLOR[c.priority ?? ""] ?? "var(--fg)", background: `color-mix(in srgb, ${PRIO_COLOR[c.priority ?? ""] ?? "var(--fg)"} 15%, transparent)` }}>
                    {c.priority ?? "—"}
                  </span>
                </td>
                <td className={`px-3 py-3 font-mono text-2xl font-bold tabular ${hot ? "text-[var(--critical)]" : ""}`} title={c.review_deadline_at ?? ""}>
                  {c.review_deadline_at ? cd.label : "—"}
                </td>
                <td className="px-3 py-3"><PriorityChip value={c.journey_status} /></td>
                <td className="px-3 py-3 font-mono text-lg">{code(c.transfer_station_id)}</td>
                <td className="px-3 py-3"><PriorityChip value={c.status} /></td>
                <td className="px-3 py-3 font-mono text-sm text-[var(--muted)]">{rel(c.opened_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length === 0 && (
        <p className="py-16 text-center font-mono text-lg text-[var(--muted)]">All clear — no active transfer-risk cases.</p>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="text-right">
      <div className="text-4xl font-bold leading-none" style={tone ? { color: tone } : undefined}>{value}</div>
      <div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">{label}</div>
    </div>
  );
}
