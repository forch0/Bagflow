"use client";

// Chart primitives — Recharts + hand-rolled MetricCard/CoverageBadge
// (docs/frontend/02: Tremor rejected for React 19).

import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { minutesAgo } from "@/lib/format";

export function MetricCard({ label, value, sub, accent }: { label: string; value: string | number; sub?: string; accent?: string }) {
  return (
    <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
      <div className={`font-mono text-2xl tabular ${accent ?? ""}`}>{value}</div>
      <div className="mt-0.5 text-[10px] uppercase tracking-wide text-[var(--muted)]">{label}</div>
      {sub && <div className="mt-0.5 text-[10px] text-[var(--muted)]">{sub}</div>}
    </div>
  );
}

export interface Coverage {
  events_received: number;
  sources_included: number;
  earliest_received_at: string | null;
  latest_received_at: string | null;
  window: { from: string | null; to: string | null };
}

export function CoverageBadge({ coverage }: { coverage?: Coverage }) {
  if (!coverage) return null;
  const ageMin = minutesAgo(coverage.latest_received_at);
  const stale = ageMin !== null && ageMin > 15;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium ${
        stale ? "border-[var(--high)]/40 text-[var(--high)]" : "border-[var(--border)] text-[var(--muted)]"
      }`}
      title={`${coverage.events_received} events · ${coverage.sources_included} sources`}
    >
      {stale ? "STALE" : "fresh"} · {ageMin !== null ? `${ageMin}m old` : "no events"} · n={coverage.events_received}
    </span>
  );
}

const TIP_STYLE = {
  backgroundColor: "#111827",
  border: "1px solid #1f2937",
  borderRadius: 4,
  fontSize: 11,
  color: "#e5e7eb",
};

export function MiniBars({ data, xKey, yKey, color = "#38bdf8", colorMap }: {
  data: Record<string, unknown>[];
  xKey: string;
  yKey: string;
  color?: string;
  colorMap?: Record<string, string>;
}) {
  return (
    <ResponsiveContainer width="100%" height={160}>
      <BarChart data={data} margin={{ top: 4, right: 8, bottom: 4, left: -18 }}>
        <XAxis dataKey={xKey} tick={{ fontSize: 10, fill: "#94a3b8" }} stroke="#1f2937" />
        <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} stroke="#1f2937" />
        <Tooltip contentStyle={TIP_STYLE} cursor={{ fill: "#16202e" }} />
        <Bar dataKey={yKey} radius={[2, 2, 0, 0]}>
          {colorMap
            ? data.map((d, i) => <Cell key={i} fill={colorMap[String(d[xKey])] ?? color} />)
            : null}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Panel({ title, coverage, children }: { title: string; coverage?: Coverage; children: React.ReactNode }) {
  return (
    <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-xs font-semibold tracking-wide text-[var(--muted)]">{title}</span>
        <CoverageBadge coverage={coverage} />
      </div>
      {children}
    </div>
  );
}
