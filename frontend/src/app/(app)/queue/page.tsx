"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { get } from "@/lib/api";
import { countdown, rel, utc, utcDateTime } from "@/lib/format";
import type { CaseRow, Page } from "@/lib/types";
import { ConfidenceDot, PriorityChip, RiskBadge, StatusChip } from "@/components/ops";

const STATUS_OPTS = ["", "OPEN", "ACKNOWLEDGED", "INVESTIGATING", "ACTION_REQUIRED", "ESCALATED", "AWAITING_VERIFICATION", "RECOVERED", "MISSED_CONNECTION", "CANCELLED", "CLOSED"];
const RISK_OPTS = ["", "CRITICAL", "HIGH", "MEDIUM", "LOW"];
const PRIO_OPTS = ["", "P1_CRITICAL", "P2_HIGH", "P3_MEDIUM", "P4_LOW"];
const SORT_OPTS = ["priority", "deadline", "age"];

function Sel({ value, onChange, opts, label }: { value: string; onChange: (v: string) => void; opts: string[]; label: string }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      title={label}
      className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs text-foreground outline-none focus:border-[var(--medium)]"
    >
      {opts.map((o) => (
        <option key={o} value={o}>{o || `All ${label}`}</option>
      ))}
    </select>
  );
}

export default function QueuePage() {
  return (
    <Suspense>
      <QueueInner />
    </Suspense>
  );
}

function QueueInner() {
  const router = useRouter();
  const params = useSearchParams();
  const [status, setStatus] = useState(params.get("status") ?? "");
  const [risk, setRisk] = useState(params.get("risk") ?? "");
  const [prio, setPrio] = useState(params.get("priority") ?? "");
  const [sort, setSort] = useState(params.get("sort") ?? "priority");
  const [mine, setMine] = useState(params.get("mine") === "true");
  const [overdue, setOverdue] = useState(params.get("overdue") === "true");
  const [sel, setSel] = useState(0);
  const tbody = useRef<HTMLTableSectionElement>(null);

  const qs = useMemo(() => {
    const p = new URLSearchParams({ limit: "100", sort });
    if (status) p.set("status", status);
    if (risk) p.set("risk_level", risk);
    if (mine) p.set("assigned_to_me", "true");
    if (overdue) p.set("overdue", "true");
    return p.toString();
  }, [status, risk, sort, mine, overdue]);

  const cases = useQuery({
    queryKey: ["cases", "queue", qs],
    queryFn: () => get<Page<CaseRow>>(`/recovery-cases?${qs}`),
    refetchInterval: 30_000,
  });

  const items = useMemo(() => {
    const rows = cases.data?.items ?? [];
    return prio ? rows.filter((c) => c.priority === prio) : rows;
  }, [cases.data, prio]);

  // keyboard triage: j/k navigate, Enter opens (Linear/PagerDuty pattern)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input,select,textarea")) return;
      if (e.key === "j") setSel((s) => Math.min(s + 1, items.length - 1));
      else if (e.key === "k") setSel((s) => Math.max(s - 1, 0));
      else if (e.key === "Enter" && items[sel]) router.push(`/cases/${items[sel].id}`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items, sel, router]);

  useEffect(() => {
    tbody.current
      ?.querySelector(`tr[data-idx="${sel}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  // reset row selection when filters change — adjust-during-render pattern
  const [lastQs, setLastQs] = useState(qs);
  if (qs !== lastQs) {
    setLastQs(qs);
    setSel(0);
  }

  return (
    <div className="p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h1 className="mr-2 text-sm font-semibold tracking-wide text-[var(--muted)]">RECOVERY QUEUE</h1>
        <Sel value={status} onChange={setStatus} opts={STATUS_OPTS} label="status" />
        <Sel value={risk} onChange={setRisk} opts={RISK_OPTS} label="risk" />
        <Sel value={prio} onChange={setPrio} opts={PRIO_OPTS} label="priority" />
        <Sel value={sort} onChange={setSort} opts={SORT_OPTS} label="sort" />
        <label className="flex items-center gap-1 text-xs text-[var(--muted)]">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> assigned to me
        </label>
        <label className="flex items-center gap-1 text-xs text-[var(--muted)]">
          <input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} /> overdue
        </label>
        <span className="ml-auto font-mono text-xs tabular text-[var(--muted)]">
          {items.length} case{items.length === 1 ? "" : "s"}
          {cases.data?.next_cursor ? " +" : ""}
        </span>
      </div>

      <table className="w-full border-collapse text-xs">
        <thead>
          <tr className="border-b border-[var(--border)] text-left text-[var(--muted)]">
            {["", "Priority", "Case", "Bag", "Flight", "Risk", "T-cutoff", "Journey", "Confidence", "Status", "Age"].map((h) => (
              <th key={h} className="px-2 py-1.5 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody ref={tbody}>
          {items.map((c, i) => {
            const cd = countdown(c.review_deadline_at);
            const unack = c.status === "OPEN";
            return (
              <tr
                key={c.id}
                data-idx={i}
                onClick={() => router.push(`/cases/${c.id}`)}
                onMouseEnter={() => setSel(i)}
                className={`cursor-pointer border-b border-[var(--border)] transition-colors ${
                  i === sel ? "bg-[var(--hover)]" : "hover:bg-[var(--hover)]"
                } ${unack ? "font-medium" : "text-[var(--muted)]"}`}
              >
                <td className="w-4 px-1 py-1">
                  {unack && <span className="inline-block h-1.5 w-1.5 rounded-full bg-[var(--medium)]" />}
                </td>
                <td className="px-2 py-1"><PriorityChip value={c.priority} /></td>
                <td className="px-2 py-1 font-mono">{c.case_number}</td>
                <td className="px-2 py-1 font-mono">
                  <Link
                    href={`/bags/${c.bag_id}`}
                    onClick={(e) => e.stopPropagation()}
                    className="hover:text-[var(--medium)]"
                  >
                    {c.bag_tag_reference ?? "—"}
                  </Link>
                </td>
                <td className="px-2 py-1 font-mono">
                  {c.outbound_flight_id ? (
                    <Link href={`/flights/${c.outbound_flight_id}`} onClick={(e) => e.stopPropagation()} className="hover:text-[var(--medium)]">
                      → flight
                    </Link>
                  ) : "—"}
                </td>
                <td className="px-2 py-1"><RiskBadge category={c.risk_category} score={c.risk_score} /></td>
                <td
                  className={`px-2 py-1 font-mono tabular ${cd.overdue ? "text-[var(--critical)]" : cd.minutes < 15 ? "text-[var(--high)]" : ""}`}
                  title={utcDateTime(c.review_deadline_at)}
                >
                  {cd.label}
                </td>
                <td className="px-2 py-1"><StatusChip value={c.journey_status} /></td>
                <td className="px-2 py-1"><ConfidenceDot value={c.data_confidence} /></td>
                <td className="px-2 py-1"><StatusChip value={c.status} /></td>
                <td className="px-2 py-1 font-mono tabular" title={utc(c.opened_at)}>{rel(c.opened_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {items.length === 0 && !cases.isPending && (
        <p className="py-16 text-center text-sm text-[var(--muted)]">
          No cases match — all journeys healthy.
        </p>
      )}
      <p className="mt-3 text-[10px] text-[var(--muted)]">
        j/k navigate · Enter open · unread dot = unacknowledged
      </p>
    </div>
  );
}
