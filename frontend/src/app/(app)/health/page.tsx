"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, get, post } from "@/lib/api";
import { rel, utc } from "@/lib/format";
import { useAuth } from "@/lib/auth";
import type { Page } from "@/lib/types";
import { Panel } from "@/components/charts";

interface Source {
  id: string;
  name: string;
  source_type: string;
  status: string;
  last_event_at: string | null;
  health: string;
}

interface QuarantinedRow {
  id: string;
  source_system_id: string;
  source_event_id: string | null;
  received_at: string;
  reason: string;
  detail: string | null;
}

export default function HealthPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const sources = useQuery({ queryKey: ["sources"], queryFn: () => get<Page<Source>>("/integrations/sources"), refetchInterval: 30_000 });
  const quarantine = useQuery({
    queryKey: ["quarantine", reason],
    queryFn: () => get<Page<QuarantinedRow>>(`/integrations/quarantine?limit=100${reason ? `&reason=${reason}` : ""}`),
    refetchInterval: 30_000,
  });
  const sourceName = new Map((sources.data?.items ?? []).map((s) => [s.id, s.name]));

  const reprocess = useMutation({
    mutationFn: (rawId: string) =>
      post(`/integrations/quarantine/${rawId}/reprocess`, undefined, { "Idempotency-Key": `ui-reproc-${rawId}` }),
    onSuccess: () => {
      setMsg("requeued — will re-normalise through the pipeline");
      qc.invalidateQueries({ queryKey: ["quarantine"] });
      setTimeout(() => setMsg(null), 4000);
    },
    onError: (e) => setMsg(e instanceof ApiError ? (e.detail ?? e.title) : "reprocess failed"),
  });

  return (
    <div className="space-y-4 p-4">
      <h1 className="text-sm font-semibold tracking-wide text-[var(--muted)]">INTEGRATION &amp; DATA HEALTH</h1>

      <Panel title="SOURCES">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-[var(--muted)]">
              {["source", "type", "status", "health", "last event"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {(sources.data?.items ?? []).map((s) => (
              <tr key={s.id} className="border-t border-[var(--border)]">
                <td className="px-2 py-1.5 font-mono">{s.name}</td>
                <td className="px-2 py-1.5 font-mono text-[10px] text-[var(--muted)]">{s.source_type}</td>
                <td className="px-2 py-1.5 font-mono text-[10px]">{s.status}</td>
                <td className="px-2 py-1.5">
                  <span className={`inline-flex items-center gap-1.5 font-mono text-[10px] ${s.health === "HEALTHY" ? "text-emerald-400" : "text-[var(--high)]"}`}>
                    <span className={`h-2 w-2 rounded-full ${s.health === "HEALTHY" ? "bg-emerald-400" : "bg-amber-400"}`} />
                    {s.health}
                  </span>
                </td>
                <td className="px-2 py-1.5 font-mono text-[10px] text-[var(--muted)]" title={s.last_event_at ?? ""}>
                  {s.last_event_at ? `${utc(s.last_event_at)} · ${rel(s.last_event_at)}` : "no events"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>

      <Panel title="QUARANTINE">
        <div className="mb-2 flex items-center gap-2">
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="filter by reason (e.g. INVALID_SCHEMA)"
            className="w-64 rounded border border-[var(--border)] bg-transparent px-2 py-1 font-mono text-xs outline-none focus:border-[var(--medium)]"
          />
          <span className="font-mono text-[10px] text-[var(--muted)]">{quarantine.data?.items.length ?? 0} items</span>
          {msg && <span className="text-[10px] text-emerald-400">{msg}</span>}
        </div>
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-[var(--muted)]">
              {["received", "source", "source_event_id", "reason", "detail", ""].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {(quarantine.data?.items ?? []).map((r) => (
              <tr key={r.id} className="border-t border-[var(--border)]">
                <td className="px-2 py-1.5 font-mono text-[10px] tabular" title={r.received_at}>{utc(r.received_at)}</td>
                <td className="px-2 py-1.5 font-mono text-[10px]">{sourceName.get(r.source_system_id) ?? r.source_system_id.slice(0, 8)}</td>
                <td className="px-2 py-1.5 font-mono text-[10px] text-[var(--muted)]">{r.source_event_id ?? "—"}</td>
                <td className="px-2 py-1.5"><span className="rounded bg-[var(--high)]/15 px-1.5 py-0.5 font-mono text-[10px] text-[var(--high)]">{r.reason}</span></td>
                <td className="max-w-xs truncate px-2 py-1.5 text-[10px] text-[var(--muted)]" title={r.detail ?? ""}>{r.detail ?? "—"}</td>
                <td className="px-2 py-1.5">
                  {can("integrations:reprocess") && (
                    <button
                      onClick={() => reprocess.mutate(r.id)}
                      disabled={reprocess.isPending}
                      className="rounded border border-[var(--medium)]/40 px-1.5 py-0.5 text-[10px] text-[var(--medium)] hover:bg-[var(--medium)]/10 disabled:opacity-40"
                    >
                      reprocess
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {(quarantine.data?.items ?? []).length === 0 && !quarantine.isPending && (
          <p className="py-6 text-center text-xs text-[var(--muted)]">Quarantine empty — all events normalising cleanly.</p>
        )}
      </Panel>
    </div>
  );
}
