"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { rel, utc } from "@/lib/format";
import { useStations } from "@/lib/stations";
import { MetricCard, MiniBars, Panel, type Coverage } from "@/components/charts";

const TABS = ["transfer", "recovery", "event quality", "risk", "handoffs"] as const;

type AnyMetrics = Record<string, unknown> & { sources?: { source: string; events: number; last_event_at: string | null }[] };
interface MetricsResp { metrics: AnyMetrics; data_coverage: Coverage }
interface HandoffRow { station_id: string; stage: string; period: string; samples: number; median_min: number; mean_min: number; max_min: number }
interface HandoffResp { items: HandoffRow[]; data_coverage: Coverage }

const pct = (v: unknown) => (v == null ? "—" : `${Number(v).toFixed(1)}%`);
const num = (v: unknown, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
const int = (v: unknown) => (v == null ? "—" : String(v));

function useMetrics(ep: string) {
  return useQuery({ queryKey: ["analytics", ep], queryFn: () => get<MetricsResp>(`/analytics/${ep}`), refetchInterval: 60_000 });
}

export default function AnalyticsPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("transfer");
  const { code } = useStations();

  const transfer = useMetrics("transfer-performance");
  const recovery = useMetrics("recovery-performance");
  const quality = useMetrics("event-quality");
  const risk = useMetrics("risk-performance");
  const handoffs = useQuery({ queryKey: ["analytics", "handoff-latency"], queryFn: () => get<HandoffResp>(`/analytics/handoff-latency`), refetchInterval: 60_000 });

  const tm = transfer.data?.metrics;
  const rm = recovery.data?.metrics;
  const qm = quality.data?.metrics;
  const km = risk.data?.metrics;

  return (
    <div className="p-4">
      <div className="mb-3 flex items-center gap-1">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded px-3 py-1 text-xs font-medium ${
              tab === t ? "bg-[var(--hover)] text-foreground" : "text-[var(--muted)] hover:bg-[var(--hover)]"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "transfer" && tm && (
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-3">
            <MetricCard label="transfer bags" value={int(tm.transfer_bags_total)} />
            <MetricCard label="success rate" value={pct(tm.connection_success_rate)} accent="text-emerald-400" />
            <MetricCard label="missed rate" value={pct(tm.missed_connection_rate)} accent={Number(tm.missed_connection_rate) > 0 ? "text-[var(--critical)]" : ""} />
            <MetricCard label="loaded on time" value={pct(tm.bags_loaded_on_time_pct)} sub={`${int(tm.bags_loaded_on_time)} bags`} />
          </div>
          <Panel title="JOURNEY OUTCOMES" coverage={transfer.data?.data_coverage}>
            <MiniBars
              data={[
                { name: "flagged at-risk", value: Number(tm.flagged_at_risk_rate ?? 0) },
                { name: "on time", value: Number(tm.bags_loaded_on_time_pct ?? 0) },
                { name: "success", value: Number(tm.connection_success_rate ?? 0) },
              ]}
              xKey="name" yKey="value"
            />
          </Panel>
        </div>
      )}

      {tab === "recovery" && rm && (
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-3">
            <MetricCard label="cases" value={int(rm.cases_total)} />
            <MetricCard label="detect→open" value={`${num(rm.time_detect_to_open_min_median)}m`} />
            <MetricCard label="open→ack" value={rm.time_open_to_ack_min_median == null ? "—" : `${num(rm.time_open_to_ack_min_median)}m`} />
            <MetricCard label="resolution" value={`${num(rm.time_to_resolution_min_median)}m`} sub="median" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Panel title="RESPONSE TARGETS" coverage={recovery.data?.data_coverage}>
              <div className="space-y-1 text-xs">
                <div className="flex justify-between"><span className="text-[var(--muted)]">ack within target</span><span className="font-mono tabular">{pct(rm.ack_within_target_pct)}</span></div>
                <div className="flex justify-between"><span className="text-[var(--muted)]">recovery rate (intervened)</span><span className="font-mono tabular">{pct(rm.recovery_rate_intervened)}</span></div>
                <div className="flex justify-between"><span className="text-[var(--muted)]">unresolved at cutoff</span><span className="font-mono tabular text-[var(--high)]">{pct(rm.unresolved_at_cutoff_pct)}</span></div>
              </div>
            </Panel>
            <Panel title="RESOLUTION TIME BY OUTCOME (min, median)" coverage={recovery.data?.data_coverage}>
              <MiniBars
                data={Object.entries((rm.time_to_resolution_by_code as Record<string, number>) ?? {}).map(([name, value]) => ({ name: name.replace(/_/g, " ").toLowerCase(), value }))}
                xKey="name" yKey="value"
              />
            </Panel>
          </div>
        </div>
      )}

      {tab === "event quality" && qm && (
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-3">
            <MetricCard label="events received" value={int(qm.events_received)} />
            <MetricCard label="quarantined" value={`${int(qm.events_quarantined)}`} sub={pct(qm.quarantine_rate)} accent={Number(qm.events_quarantined) ? "text-[var(--high)]" : ""} />
            <MetricCard label="duplicate rate" value={pct(qm.duplicate_event_rate)} />
            <MetricCard label="delayed rate" value={pct(qm.delayed_event_rate)} accent={Number(qm.delayed_event_rate) > 50 ? "text-[var(--high)]" : ""} />
          </div>
          <Panel title="SOURCE AVAILABILITY" coverage={quality.data?.data_coverage}>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-[var(--muted)]">{["source", "events", "last event"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {(qm.sources ?? []).map((s) => (
                  <tr key={s.source} className="border-t border-[var(--border)]">
                    <td className="px-2 py-1 font-mono">{s.source}</td>
                    <td className="px-2 py-1 font-mono tabular">{s.events}</td>
                    <td className="px-2 py-1 font-mono text-[10px] text-[var(--muted)]">{s.last_event_at ? `${utc(s.last_event_at)} · ${rel(s.last_event_at)}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      )}

      {tab === "risk" && km && (
        <div className="space-y-3">
          <div className="grid grid-cols-4 gap-3">
            <MetricCard label="cases opened" value={int(km.cases_opened)} />
            <MetricCard label="precision" value={pct(km.alert_precision)} sub="vs verified outcomes" />
            <MetricCard label="recall" value={pct(km.alert_recall)} sub={`${int(km.missed_with_case)}/${int(km.missed_journeys)} missed flagged`} />
            <MetricCard label="lead time" value={`${num(km.lead_time_min_median, 0)}m`} sub="median alert→cutoff" />
          </div>
          <Panel title="FALSE-POSITIVE WORKLOAD" coverage={risk.data?.data_coverage}>
            <div className="flex items-baseline gap-4">
              <span className="font-mono text-2xl tabular">{int(km.false_alarms)}</span>
              <span className="text-xs text-[var(--muted)]">false alarms · {num(km.false_positive_task_minutes, 0)} task-minutes</span>
            </div>
          </Panel>
        </div>
      )}

      {tab === "handoffs" && handoffs.data && (
        <Panel title="HANDOFF LATENCY — consecutive milestones by station·stage·period" coverage={handoffs.data.data_coverage}>
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[var(--muted)]">
                {["stage", "station", "period", "samples", "median", "mean", "max"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {handoffs.data.items.map((r, i) => (
                <tr key={i} className="border-t border-[var(--border)]">
                  <td className="px-2 py-1 font-mono text-[10px]">{r.stage.replace("BAG_", "").replace("BAG_", "")}</td>
                  <td className="px-2 py-1 font-mono">{code(r.station_id)}</td>
                  <td className="px-2 py-1 font-mono text-[10px] text-[var(--muted)]">{r.period}</td>
                  <td className="px-2 py-1 font-mono tabular">{r.samples}</td>
                  <td className="px-2 py-1 font-mono tabular">{num(r.median_min)}m</td>
                  <td className="px-2 py-1 font-mono tabular text-[var(--muted)]">{num(r.mean_min)}m</td>
                  <td className={`px-2 py-1 font-mono tabular ${r.max_min > 15 ? "text-[var(--high)]" : "text-[var(--muted)]"}`}>{num(r.max_min)}m</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  );
}
