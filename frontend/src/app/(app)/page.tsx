"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { get } from "@/lib/api";
import { countdown, rel, utc } from "@/lib/format";
import { useStations } from "@/lib/stations";
import type { CaseRow, FlightRow, Page, TaskItem } from "@/lib/types";
import { PriorityChip, StatusChip } from "@/components/ops";

interface Source {
  id: string;
  name: string;
  source_type: string;
  status: string;
  last_event_at: string | null;
  health: string;
}

function Card({ label, value, href, accent }: { label: string; value: number | string; href: string; accent?: string }) {
  return (
    <Link href={href} className="rounded border border-[var(--border)] bg-[var(--panel)] p-3 hover:bg-[var(--hover)]">
      <div className={`font-mono text-2xl tabular ${accent ?? ""}`}>{value}</div>
      <div className="mt-0.5 text-[10px] uppercase tracking-wide text-[var(--muted)]">{label}</div>
    </Link>
  );
}

export default function OverviewPage() {
  const { code } = useStations();
  const open = useQuery({ queryKey: ["cases", "open"], queryFn: () => get<Page<CaseRow>>("/recovery-cases?limit=200"), refetchInterval: 30_000 });
  const risky = useQuery({ queryKey: ["flights", "risky"], queryFn: () => get<Page<FlightRow>>("/flights?has_risk=true"), refetchInterval: 30_000 });
  const overdueTasks = useQuery({ queryKey: ["tasks", "overdue"], queryFn: () => get<Page<TaskItem>>("/tasks?overdue=true"), refetchInterval: 30_000 });
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => get<Page<Source>>("/integrations/sources"), refetchInterval: 60_000 });

  const items = open.data?.items ?? [];
  const live = items.filter((c) => !["RECOVERED", "CANCELLED", "MISSED_CONNECTION", "CLOSED"].includes(c.status));
  const critical = live.filter((c) => c.priority === "P1_CRITICAL").length;
  const high = live.filter((c) => c.priority === "P2_HIGH").length;
  const awaitingAck = live.filter((c) => c.status === "OPEN").length;
  const staleSources = (sources.data?.items ?? []).filter((s) => s.health === "STALE");

  return (
    <div className="space-y-4 p-4">
      <h1 className="text-sm font-semibold tracking-wide text-[var(--muted)]">OPERATIONS OVERVIEW</h1>

      <div className="grid grid-cols-5 gap-3">
        <Card label="open cases" value={live.length} href="/queue" />
        <Card label="critical" value={critical} href="/queue?priority=P1_CRITICAL" accent={critical ? "text-[var(--critical)]" : ""} />
        <Card label="high" value={high} href="/queue?priority=P2_HIGH" accent={high ? "text-[var(--high)]" : ""} />
        <Card label="awaiting ack" value={awaitingAck} href="/queue?status=OPEN" accent={awaitingAck ? "text-[var(--medium)]" : ""} />
        <Card label="overdue tasks" value={overdueTasks.data?.items.length ?? "—"} href="/health" accent={(overdueTasks.data?.items.length ?? 0) ? "text-[var(--high)]" : ""} />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold tracking-wide text-[var(--muted)]">AT-RISK FLIGHTS</span>
            <Link href="/flights?has_risk=1" className="text-[10px] text-[var(--medium)] hover:underline">all →</Link>
          </div>
          {(risky.data?.items ?? []).map((f) => {
            const cd = countdown(f.baggage_cutoff_at);
            return (
              <Link key={f.id} href={`/flights/${f.id}`} className="mb-1 flex items-center gap-3 rounded border border-[var(--border)] px-2 py-1.5 text-xs hover:bg-[var(--hover)]">
                <span className="font-mono font-medium">{f.flight_number}</span>
                <span className="font-mono text-[10px] text-[var(--muted)]">{code(f.origin_station_id)} → {code(f.destination_station_id)}</span>
                <StatusChip value={f.flight_status} />
                <span className={`ml-auto font-mono tabular ${cd.overdue ? "text-[var(--critical)]" : "text-[var(--high)]"}`}>{cd.label}</span>
              </Link>
            );
          })}
          {(risky.data?.items ?? []).length === 0 && <p className="text-xs text-[var(--muted)]">No at-risk flights.</p>}
        </div>

        <div className="space-y-3">
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold tracking-wide text-[var(--muted)]">SOURCE HEALTH</span>
              <Link href="/health" className="text-[10px] text-[var(--medium)] hover:underline">data health →</Link>
            </div>
            {(sources.data?.items ?? []).map((s) => (
              <div key={s.id} className="mb-1 flex items-center gap-2 text-xs">
                <span className={`h-2 w-2 rounded-full ${s.health === "HEALTHY" ? "bg-emerald-400" : "bg-amber-400"}`} />
                <span className="font-mono">{s.name}</span>
                <span className={`ml-auto font-mono text-[10px] ${s.health === "STALE" ? "text-[var(--high)]" : "text-[var(--muted)]"}`}>
                  {s.health}{s.last_event_at ? ` ${rel(s.last_event_at)}` : " · no events"}
                </span>
              </div>
            ))}
            {staleSources.length > 0 && (
              <div className="mt-1 text-[10px] text-[var(--high)]">{staleSources.length} source{staleSources.length > 1 ? "s" : ""} stale — evidence may be missing</div>
            )}
          </div>

          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold tracking-wide text-[var(--muted)]">TOP OF QUEUE</span>
              <Link href="/queue" className="text-[10px] text-[var(--medium)] hover:underline">queue →</Link>
            </div>
            {live.slice(0, 6).map((c) => (
              <Link key={c.id} href={`/cases/${c.id}`} className="mb-1 flex items-center gap-2 rounded border border-[var(--border)] px-2 py-1 text-xs hover:bg-[var(--hover)]">
                <PriorityChip value={c.priority} />
                <span className="font-mono">{c.case_number}</span>
                <span className="font-mono text-[10px] text-[var(--muted)]">{c.bag_tag_reference}</span>
                <span className="ml-auto font-mono text-[10px] tabular text-[var(--muted)]" title={utc(c.opened_at)}>{rel(c.opened_at)}</span>
              </Link>
            ))}
            {live.length === 0 && <p className="text-xs text-[var(--muted)]">Queue clear.</p>}
          </div>
        </div>
      </div>
    </div>
  );
}
