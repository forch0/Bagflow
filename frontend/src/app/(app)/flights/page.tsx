"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { get } from "@/lib/api";
import { countdown, utc } from "@/lib/format";
import { useStations } from "@/lib/stations";
import type { FlightRow, Page } from "@/lib/types";

const STATUS_TONE: Record<string, string> = {
  DELAYED: "text-[var(--high)]",
  CANCELLED: "text-[var(--critical)]",
  DEPARTED: "text-emerald-400",
  ARRIVED: "text-emerald-400",
};

export default function FlightsPage() {
  const { code } = useStations();
  const [atRisk, setAtRisk] = useState(false);
  const [status, setStatus] = useState("");
  const qs = new URLSearchParams({ limit: "100" });
  if (atRisk) qs.set("has_risk", "true");
  if (status) qs.set("status", status);

  const flights = useQuery({
    queryKey: ["flights", qs.toString()],
    queryFn: () => get<Page<FlightRow>>(`/flights?${qs}`),
    refetchInterval: 30_000,
  });
  const items = flights.data?.items ?? [];

  return (
    <div className="p-4">
      <div className="mb-3 flex items-center gap-3">
        <h1 className="text-sm font-semibold tracking-wide text-[var(--muted)]">FLIGHTS</h1>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
          <option value="">all status</option>
          {["SCHEDULED", "DELAYED", "DEPARTED", "ARRIVED", "CANCELLED"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <label className="flex items-center gap-1.5 text-xs text-[var(--muted)]">
          <input type="checkbox" checked={atRisk} onChange={(e) => setAtRisk(e.target.checked)} />
          has risk
        </label>
        <span className="ml-auto font-mono text-xs tabular text-[var(--muted)]">{items.length}</span>
      </div>
      <table className="w-full border-collapse text-xs">
        <thead>
          <tr className="border-b border-[var(--border)] text-left text-[var(--muted)]">
            {["Flight", "Route", "Status", "STD", "ETD", "ATD", "Bag cutoff", ""].map((h) => (
              <th key={h} className="px-2 py-1.5 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((f) => {
            const cd = countdown(f.baggage_cutoff_at);
            return (
              <tr key={f.id} className="border-b border-[var(--border)] hover:bg-[var(--hover)]">
                <td className="px-2 py-1.5 font-mono font-medium">
                  <Link href={`/flights/${f.id}`} className="hover:text-[var(--medium)]">{f.flight_number}</Link>
                </td>
                <td className="px-2 py-1.5 font-mono text-[var(--muted)]">{code(f.origin_station_id)} → {code(f.destination_station_id)}</td>
                <td className={`px-2 py-1.5 font-mono ${STATUS_TONE[f.flight_status] ?? ""}`}>{f.flight_status}</td>
                <td className="px-2 py-1.5 font-mono tabular">{utc(f.scheduled_departure_at)}</td>
                <td className="px-2 py-1.5 font-mono tabular">{f.estimated_departure_at !== f.scheduled_departure_at ? utc(f.estimated_departure_at) : "—"}</td>
                <td className="px-2 py-1.5 font-mono tabular">{utc(f.actual_departure_at)}</td>
                <td className={`px-2 py-1.5 font-mono tabular ${cd.overdue ? "text-[var(--critical)]" : cd.minutes < 15 ? "text-[var(--high)]" : ""}`}>{cd.label}</td>
                <td className="px-2 py-1.5">
                  <Link href={`/flights/${f.id}`} className="text-[var(--medium)] hover:underline">summary →</Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {items.length === 0 && !flights.isPending && (
        <p className="py-16 text-center text-sm text-[var(--muted)]">No flights match.</p>
      )}
    </div>
  );
}
