"use client";

import { Suspense, use, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ApiError, get, idemKey, post } from "@/lib/api";
import { rel, utc, utcDateTime } from "@/lib/format";
import { useAuth } from "@/lib/auth";
import type { CanonicalEvent, Journey, Page } from "@/lib/types";
import { ConfidenceDot, StatusChip } from "@/components/ops";

const EVENT_TYPES = [
  "BAG_ACCEPTED", "BAG_LOADED", "BAG_UNLOADED", "BAG_TRANSFER_DELIVERED",
  "BAG_TRANSFER_RECEIVED", "BAG_SORTED", "BAG_SENT_TO_LOADING",
  "BAG_LOADING_CONFIRMED", "BAG_CONNECTION_MISSED", "BAG_RECOVERY_CONFIRMED",
];

const MS_STYLE: Record<string, { dot: string; label: string }> = {
  CONFIRMED: { dot: "bg-emerald-400 border-emerald-400", label: "confirmed" },
  EXPECTED: { dot: "border-slate-500", label: "expected" },
  OVERDUE: { dot: "bg-amber-400 border-amber-400", label: "overdue" },
  MISSING: { dot: "bg-red-500 border-red-500", label: "missing" },
  SUPERSEDED: { dot: "bg-slate-600 border-slate-600 line-through", label: "superseded" },
};

function EventChip({ e }: { e: CanonicalEvent }) {
  return (
    <div className="rounded border border-[var(--border)] bg-[var(--panel)] px-2.5 py-1.5 text-xs">
      <div className="flex items-center gap-2">
        <span className="font-mono font-medium">{e.event_type}</span>
        <ConfidenceDot value={e.confidence} />
        {e.is_correction && <span className="text-[var(--high)]">correction</span>}
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 font-mono tabular text-[var(--muted)]">
        <span title="event time">ev {utc(e.event_time)}</span>
        <span title="ingested">in {utc(e.ingested_at)}</span>
        {e.location_reference && <span>@{e.location_reference}</span>}
        {e.flight_reference && <span>✈{e.flight_reference}</span>}
      </div>
    </div>
  );
}

export default function BagJourneyPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense>
      <BagJourneyInner params={params} />
    </Suspense>
  );
}

function BagJourneyInner({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const journey = useQuery({ queryKey: ["journey", id], queryFn: () => get<Journey>(`/bags/${id}/journey`) });
  const events = useQuery({ queryKey: ["bag-events", id], queryFn: () => get<Page<CanonicalEvent>>(`/bags/${id}/events`) });
  const risk = useQuery({
    queryKey: ["journey-risk", journey.data?.journey_id],
    queryFn: () => get<{ risk_score: number; risk_category: string; contributing_factors: { code: string; detail: string; weight: number }[] }>(`/bag-journeys/${journey.data!.journey_id}/risk`),
    enabled: !!journey.data?.journey_id,
  });
  const [showAll, setShowAll] = useState(false);
  const { can } = useAuth();
  const qc = useQueryClient();
  const [manual, setManual] = useState({ event_type: "BAG_UNLOADED", station: "LHR", flight_reference: "", location_reference: "", note: "" });
  const [manualErr, setManualErr] = useState<string | null>(null);
  const [manualOk, setManualOk] = useState(false);
  const submitManual = useMutation({
    mutationFn: () =>
      post(`/events/manual`, {
        ...manual,
        bag_reference: j!.bag_tag_reference,
        flight_reference: manual.flight_reference || null,
        location_reference: manual.location_reference || null,
        event_time: new Date().toISOString(),
        attributes: {},
      }, { "Idempotency-Key": idemKey(`manual-${id}`) }),
    onSuccess: () => {
      setManualOk(true);
      setManualErr(null);
      qc.invalidateQueries({ queryKey: ["journey", id] });
      qc.invalidateQueries({ queryKey: ["bag-events", id] });
      setTimeout(() => setManualOk(false), 4000);
    },
    onError: (e) => setManualErr(e instanceof ApiError ? (e.detail ?? e.title) : "Event rejected"),
  });

  if (journey.isPending) return <div className="p-4 text-sm text-[var(--muted)]">Loading journey…</div>;
  if (journey.isError || !journey.data) return <div className="p-4 text-sm text-[var(--critical)]">Journey not found.</div>;
  const j = journey.data;
  const evs = events.data?.items ?? [];
  const shown = showAll ? evs : evs.slice(-6);

  return (
    <div className="grid grid-cols-[1fr_300px] gap-4 p-4">
      <div>
        <div className="mb-4 flex items-center gap-3">
          <h1 className="font-mono text-base font-semibold">{j.bag_tag_reference}</h1>
          <StatusChip value={j.status} />
          <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${j.data_quality === "GOOD" ? "bg-emerald-400/15 text-emerald-400" : "bg-amber-400/15 text-amber-400"}`}>
            {j.data_quality}
          </span>
          {j.quality_flags.map((f) => (
            <span key={f} className="rounded bg-[var(--critical)]/15 px-1.5 py-0.5 text-[10px] font-medium text-[var(--critical)]">{f}</span>
          ))}
        </div>

        <div className="relative ml-2 space-y-3 border-l border-[var(--border)] pl-5">
          {j.milestones.map((m, i) => {
            const s = MS_STYLE[m.status] ?? MS_STYLE.EXPECTED;
            return (
              <div key={i} className="relative">
                <span className={`absolute -left-[27px] top-1 h-3 w-3 rounded-full border-2 bg-[var(--bg)] ${s.dot}`} />
                <div className="flex items-baseline gap-2">
                  <span className={`font-mono text-xs ${m.status === "SUPERSEDED" ? "line-through" : ""}`}>{m.type}</span>
                  <span className="text-[10px] uppercase tracking-wide text-[var(--muted)]">{s.label}</span>
                  <span className="ml-auto font-mono text-[10px] tabular text-[var(--muted)]" title={utcDateTime(m.event_time ?? m.due_at)}>
                    {m.event_time ? utc(m.event_time) : m.due_at ? `due ${utc(m.due_at)}` : "—"}
                  </span>
                </div>
                {m.minutes_overdue != null && m.minutes_overdue > 0 && (
                  <div className="text-[10px] text-[var(--high)]">{Math.round(m.minutes_overdue)}m overdue</div>
                )}
              </div>
            );
          })}
          {j.expected_next_event && (
            <div className="relative opacity-60">
              <span className="absolute -left-[27px] top-1 h-3 w-3 rounded-full border-2 border-dashed border-[var(--medium)] bg-[var(--bg)]" />
              <span className="font-mono text-xs text-[var(--medium)]">→ expecting {j.expected_next_event}</span>
            </div>
          )}
        </div>

        <h2 className="mb-2 mt-6 text-xs font-semibold tracking-wide text-[var(--muted)]">EVENTS ({evs.length})</h2>
        <div className="space-y-1.5">
          {shown.map((e) => <EventChip key={e.id} e={e} />)}
        </div>
        {evs.length > 6 && (
          <button onClick={() => setShowAll((v) => !v)} className="mt-2 text-xs text-[var(--medium)] hover:underline">
            {showAll ? "show fewer" : `show all ${evs.length}`}
          </button>
        )}
      </div>

      <aside className="space-y-3">
        <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
          <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">FLIGHTS</div>
          {([
            ["inbound", j.inbound_flight],
            ["outbound", j.outbound_flight],
          ] as const).map(([leg, f]) =>
            f ? (
              <Link key={leg} href={`/flights/${f.id}`} className="mb-1.5 block rounded border border-[var(--border)] px-2 py-1.5 text-xs hover:bg-[var(--hover)]">
                <span className="text-[var(--muted)]">{leg} </span>
                <span className="font-mono font-medium">{f.flight_number}</span>
                <span className="ml-2 font-mono tabular text-[var(--muted)]">dep {utc(f.scheduled_departure_at)}</span>
              </Link>
            ) : (
              <div key={leg} className="mb-1.5 rounded border border-dashed border-[var(--border)] px-2 py-1.5 text-xs text-[var(--muted)]">{leg}: —</div>
            ),
          )}
        </div>

        {risk.data && (
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-semibold tracking-wide text-[var(--muted)]">RISK</span>
              <span className="font-mono tabular">
                <span className={risk.data.risk_category === "HIGH" || risk.data.risk_category === "CRITICAL" ? "text-[var(--critical)]" : "text-[var(--high)]"}>
                  {risk.data.risk_category}
                </span>{" "}
                {risk.data.risk_score}
              </span>
            </div>
            {risk.data.contributing_factors.map((f) => (
              <div key={f.code} className="mb-1.5 text-xs">
                <span className="font-mono text-[10px] text-[var(--high)]">+{f.weight}</span>{" "}
                <span className="text-[var(--muted)]">{f.detail}</span>
              </div>
            ))}
          </div>
        )}

        {j.last_confirmed_event && (
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">LAST CONFIRMED</div>
            <EventChip e={j.last_confirmed_event} />
            <div className="mt-1 text-[10px] text-[var(--muted)]">{rel(j.last_confirmed_event.event_time)}</div>
          </div>
        )}

        {can("events:manual") && (
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">MANUAL EVENT</div>
            <div className="space-y-1.5">
              <select
                value={manual.event_type}
                onChange={(e) => setManual((m) => ({ ...m, event_type: e.target.value }))}
                className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 font-mono text-xs"
              >
                {EVENT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              <div className="flex gap-1.5">
                <input
                  value={manual.station}
                  onChange={(e) => setManual((m) => ({ ...m, station: e.target.value }))}
                  placeholder="station"
                  className="w-20 rounded border border-[var(--border)] bg-transparent px-2 py-1 font-mono text-xs outline-none"
                />
                <input
                  value={manual.flight_reference}
                  onChange={(e) => setManual((m) => ({ ...m, flight_reference: e.target.value }))}
                  placeholder="flight (opt)"
                  className="flex-1 rounded border border-[var(--border)] bg-transparent px-2 py-1 font-mono text-xs outline-none"
                />
              </div>
              <input
                value={manual.location_reference}
                onChange={(e) => setManual((m) => ({ ...m, location_reference: e.target.value }))}
                placeholder="location (opt) — e.g. BELT_4"
                className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 text-xs outline-none"
              />
              <input
                value={manual.note}
                onChange={(e) => setManual((m) => ({ ...m, note: e.target.value }))}
                placeholder="note (opt)"
                className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 text-xs outline-none"
              />
              <button
                onClick={() => submitManual.mutate()}
                disabled={submitManual.isPending || !manual.station}
                className="w-full rounded bg-[var(--medium)]/20 py-1 text-xs font-medium text-[var(--medium)] hover:bg-[var(--medium)]/30 disabled:opacity-40"
              >
                {submitManual.isPending ? "submitting…" : "record event"}
              </button>
              {manualOk && <p className="text-[10px] text-emerald-400">accepted — event is in the pipeline</p>}
              {manualErr && <p className="text-[10px] text-[var(--critical)]">{manualErr}</p>}
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
