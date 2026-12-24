"use client";

import { Suspense, use } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { get } from "@/lib/api";
import { countdown, rel, utc } from "@/lib/format";
import { useStations } from "@/lib/stations";
import type { FlightRow, TransferSummary } from "@/lib/types";
import { PriorityChip, StatusChip } from "@/components/ops";

interface GroupedCases {
  flight_id: string;
  total: number;
  groups: Record<string, { id: string; case_number: string; bag_journey_id: string; priority: string | null; opened_at: string; resolution_code: string | null }[]>;
}

const RISK_ORDER = ["CRITICAL", "HIGH", "ELEVATED", "MEDIUM", "LOW"];
const RISK_COLOR: Record<string, string> = {
  CRITICAL: "bg-[var(--critical)]",
  HIGH: "bg-[var(--high)]",
  ELEVATED: "bg-[var(--medium)]",
  MEDIUM: "bg-[var(--medium)]",
  LOW: "bg-[var(--low)]",
};

export default function FlightDetailPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense>
      <FlightDetailInner params={params} />
    </Suspense>
  );
}

function FlightDetailInner({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { code } = useStations();
  const flight = useQuery({ queryKey: ["flight", id], queryFn: () => get<FlightRow>(`/flights/${id}`) });
  const summary = useQuery({ queryKey: ["flight-summary", id], queryFn: () => get<TransferSummary>(`/flights/${id}/transfer-summary`), refetchInterval: 30_000 });
  const cases = useQuery({ queryKey: ["flight-cases", id], queryFn: () => get<GroupedCases>(`/flights/${id}/recovery-cases`) });

  if (flight.isPending) return <div className="p-4 text-sm text-[var(--muted)]">Loading flight…</div>;
  if (flight.isError || !flight.data) return <div className="p-4 text-sm text-[var(--critical)]">Flight not found.</div>;

  const f = flight.data;
  const s = summary.data;
  const cd = countdown(f.baggage_cutoff_at);
  const riskTotal = s ? Object.values(s.risk_breakdown).reduce((a, b) => a + b, 0) : 0;

  return (
    <div className="p-4">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-lg font-semibold">{f.flight_number}</h1>
        <span className="font-mono text-xs text-[var(--muted)]">{code(f.origin_station_id)} → {code(f.destination_station_id)}</span>
        <StatusChip value={f.flight_status} />
        <span className={`font-mono text-sm tabular ${cd.overdue ? "text-[var(--critical)]" : cd.minutes < 15 ? "text-[var(--high)]" : "text-[var(--muted)]"}`}>
          cutoff {cd.label}
        </span>
        <span className="ml-auto font-mono text-xs tabular text-[var(--muted)]">dep {utc(f.scheduled_departure_at)}</span>
      </div>

      {s && (
        <>
          <div className="mb-3 grid grid-cols-5 gap-3">
            {([
              ["expected", s.expected_bags],
              ["confirmed loaded", s.confirmed_loaded],
              ["awaiting", s.awaiting],
              ["at risk", s.at_risk, s.at_risk > 0],
              ["open cases", s.open_cases, s.open_cases > 0],
            ] as const).map(([label, v, alert]) => (
              <div key={label} className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
                <div className={`font-mono text-2xl tabular ${alert ? "text-[var(--critical)]" : ""}`}>{v}</div>
                <div className="mt-0.5 text-[10px] uppercase tracking-wide text-[var(--muted)]">{label}</div>
              </div>
            ))}
          </div>

          <div className="mb-4 grid grid-cols-2 gap-3">
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
              <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">RISK DISTRIBUTION</div>
              {RISK_ORDER.filter((r) => s.risk_breakdown[r]).map((r) => {
                const n = s.risk_breakdown[r];
                return (
                  <div key={r} className="mb-1 flex items-center gap-2 text-xs">
                    <span className="w-16 font-mono text-[10px]">{r}</span>
                    <div className="h-2.5 flex-1 rounded-sm bg-[var(--border)]">
                      <div className={`h-full rounded-sm ${RISK_COLOR[r]}`} style={{ width: `${(n / Math.max(riskTotal, 1)) * 100}%` }} />
                    </div>
                    <span className="w-8 text-right font-mono tabular">{n}</span>
                  </div>
                );
              })}
              <div className="mt-2 text-[10px] text-[var(--muted)]">
                journeys: {Object.entries(s.journey_status_breakdown).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(" · ")}
              </div>
            </div>

            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
              <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">SOURCE FRESHNESS</div>
              {s.source_freshness.map((src) => (
                <div key={src.source} className="mb-1 flex items-center gap-2 text-xs">
                  <span className={`h-2 w-2 rounded-full ${src.health === "HEALTHY" ? "bg-emerald-400" : "bg-amber-400"}`} />
                  <span className="font-mono">{src.source}</span>
                  <span className={`ml-auto font-mono text-[10px] ${src.health === "STALE" ? "text-[var(--high)]" : "text-[var(--muted)]"}`}>
                    {src.health}{src.last_event_at ? ` · ${rel(src.last_event_at)}` : " · no events"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}

      <h2 className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">
        RECOVERY CASES {cases.data ? `(${cases.data.total})` : ""}
      </h2>
      {cases.data && Object.entries(cases.data.groups).map(([status, rows]) => (
        <div key={status} className="mb-3">
          <div className="mb-1 flex items-center gap-2 text-xs">
            <StatusChip value={status} />
            <span className="font-mono text-[10px] text-[var(--muted)]">{rows.length}</span>
          </div>
          <div className="space-y-1">
            {rows.slice(0, 8).map((c) => (
              <Link key={c.id} href={`/cases/${c.id}`} className="flex items-center gap-2 rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs hover:bg-[var(--hover)]">
                <span className="font-mono">{c.case_number}</span>
                <PriorityChip value={c.priority} />
                {c.resolution_code && <span className="text-[10px] text-[var(--muted)]">{c.resolution_code}</span>}
              </Link>
            ))}
            {rows.length > 8 && <div className="text-[10px] text-[var(--muted)]">+{rows.length - 8} more</div>}
          </div>
        </div>
      ))}
    </div>
  );
}
