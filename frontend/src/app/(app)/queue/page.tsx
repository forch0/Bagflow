"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { get } from "@/lib/api";
import { countdown, rel, utc } from "@/lib/format";

interface CaseRow {
  id: string;
  case_number: string;
  priority: string | null;
  status: string;
  risk_category: string | null;
  risk_score: number | null;
  data_confidence: string | null;
  journey_status: string | null;
  review_deadline_at: string | null;
  opened_at: string;
  assigned_team_id: string | null;
}

const PRIORITY_STYLE: Record<string, string> = {
  P1_CRITICAL: "text-[var(--critical)]",
  P2_HIGH: "text-[var(--high)]",
  P3_MEDIUM: "text-[var(--medium)]",
  P4_LOW: "text-[var(--low)]",
};

export default function QueuePage() {
  const cases = useQuery({
    queryKey: ["cases", "queue"],
    queryFn: () => get<{ items: CaseRow[]; next_cursor: string | null }>("/recovery-cases?limit=100"),
    refetchInterval: 30_000,
  });

  const items = cases.data?.items ?? [];

  return (
    <div className="p-4">
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-sm font-semibold tracking-wide text-[var(--muted)]">RECOVERY QUEUE</h1>
        <span className="font-mono text-xs tabular text-[var(--muted)]">{items.length} cases</span>
      </div>
      <table className="w-full border-collapse text-xs">
        <thead>
          <tr className="border-b border-[var(--border)] text-left text-[var(--muted)]">
            {["Priority", "Case", "Risk", "Score", "T-cutoff", "Journey", "Confidence", "Status", "Age"].map((h) => (
              <th key={h} className="px-2 py-1.5 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((c) => {
            const cd = countdown(c.review_deadline_at);
            const unack = c.status === "OPEN";
            return (
              <tr
                key={c.id}
                className={`border-b border-[var(--border)] hover:bg-[var(--hover)] ${unack ? "font-medium" : "text-[var(--muted)]"}`}
              >
                <td className={`px-2 py-1.5 ${PRIORITY_STYLE[c.priority ?? ""] ?? ""}`}>
                  {c.priority?.replace("P1_", "").replace("P2_", "").replace("P3_", "").replace("P4_", "") ?? "—"}
                </td>
                <td className="px-2 py-1.5 font-mono">
                  <Link href={`/cases/${c.id}`} className="hover:text-[var(--medium)]">{c.case_number}</Link>
                </td>
                <td className="px-2 py-1.5">{c.risk_category ?? "—"}</td>
                <td className="px-2 py-1.5 font-mono tabular">{c.risk_score ?? "—"}</td>
                <td className={`px-2 py-1.5 font-mono tabular ${cd.overdue ? "text-[var(--critical)]" : cd.minutes < 15 ? "text-[var(--high)]" : ""}`}>
                  {cd.label}
                </td>
                <td className="px-2 py-1.5">{c.journey_status ?? "—"}</td>
                <td className="px-2 py-1.5">
                  <span className={`inline-block h-2 w-2 rounded-full ${c.data_confidence === "SOURCE_CONFIRMED" ? "bg-emerald-400" : c.data_confidence === "LOW" ? "bg-red-500" : "bg-amber-400"}`} />
                  <span className="ml-1.5">{c.data_confidence ?? "—"}</span>
                </td>
                <td className="px-2 py-1.5">{c.status}</td>
                <td className="px-2 py-1.5 font-mono tabular" title={utc(c.opened_at)}>{rel(c.opened_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {items.length === 0 && !cases.isPending && (
        <p className="py-12 text-center text-sm text-[var(--muted)]">
          No open cases — all journeys healthy.
        </p>
      )}
    </div>
  );
}
