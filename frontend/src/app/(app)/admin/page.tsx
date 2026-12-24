"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, get, post, put } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useStations } from "@/lib/stations";
import type { Page } from "@/lib/types";
import { Panel } from "@/components/charts";

interface AdminSource { id: string; name: string; source_type: string; status: string; organisation_id: string }
interface AdminUser { id: string; email: string; display_name: string; status: string; roles: { role: string; scope_station_id: string | null; scope_area: string | null }[] }
interface AdminTeam { id: string; name: string; team_type: string; station_id: string; status: string; members: number }
interface StationConfig {
  station_id: string;
  min_connection_time_min: number;
  bag_cutoff_before_dep_min: number;
  transfer_milestone_windows: Record<string, unknown>;
  risk_thresholds: Record<string, unknown>;
  escalation_policy: Record<string, unknown>;
}

const TABS = [
  ["stations", "admin:config"],
  ["sources", "admin:sources"],
  ["users", "admin:users"],
  ["teams", "admin:teams"],
] as const;

function Field({ label, ...props }: { label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block space-y-0.5">
      <span className="text-[10px] text-[var(--muted)]">{label}</span>
      <input {...props} className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 text-xs outline-none focus:border-[var(--medium)]" />
    </label>
  );
}

export default function AdminPage() {
  const { can, me } = useAuth();
  const { stations, code } = useStations();
  const qc = useQueryClient();
  const visible = TABS.filter(([, cap]) => can(cap));
  const [tab, setTab] = useState<string>(visible[0]?.[0] ?? "stations");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  // --- stations ---
  const [stationId, setStationId] = useState<string>("");
  const config = useQuery({
    queryKey: ["station-config", stationId],
    queryFn: () => get<StationConfig>(`/admin/stations/${stationId}/config`),
    enabled: !!stationId && can("admin:config"),
  });
  const [cfgForm, setCfgForm] = useState({ min_connection_time_min: "", bag_cutoff_before_dep_min: "" });
  const saveConfig = useMutation({
    mutationFn: () => put(`/admin/stations/${stationId}/config`, {
      min_connection_time_min: cfgForm.min_connection_time_min ? Number(cfgForm.min_connection_time_min) : null,
      bag_cutoff_before_dep_min: cfgForm.bag_cutoff_before_dep_min ? Number(cfgForm.bag_cutoff_before_dep_min) : null,
    }),
    onSuccess: () => { setNote("config saved"); qc.invalidateQueries({ queryKey: ["station-config"] }); setTimeout(() => setNote(null), 3000); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "save failed"),
  });

  // --- sources ---
  const adminSources = useQuery({ queryKey: ["admin-sources"], queryFn: () => get<Page<AdminSource>>("/admin/sources"), enabled: can("admin:sources") });
  const [srcForm, setSrcForm] = useState({ name: "", source_type: "BHS" });
  const [newToken, setNewToken] = useState<string | null>(null);
  const createSource = useMutation({
    mutationFn: () => post<{ token?: string }>(`/admin/sources`, { name: srcForm.name, source_type: srcForm.source_type }),
    onSuccess: (d) => { setNewToken(d.token ?? null); setSrcForm({ name: "", source_type: "BHS" }); qc.invalidateQueries({ queryKey: ["admin-sources"] }); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "create failed"),
  });

  // --- users ---
  const users = useQuery({ queryKey: ["admin-users"], queryFn: () => get<Page<AdminUser>>("/admin/users"), enabled: can("admin:users") });
  const [userForm, setUserForm] = useState({ email: "", display_name: "", password: "", role: "TRANSFER_AGENT" });
  const createUser = useMutation({
    mutationFn: () => post(`/admin/users`, {
      email: userForm.email, display_name: userForm.display_name, password: userForm.password,
      organisation_id: me!.organisation_id,
      roles: [{ role: userForm.role, scope_station_id: stationId || stations[0]?.id || null }],
    }),
    onSuccess: () => { setNote("user created"); setUserForm({ email: "", display_name: "", password: "", role: "TRANSFER_AGENT" }); qc.invalidateQueries({ queryKey: ["admin-users"] }); setTimeout(() => setNote(null), 3000); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "create failed"),
  });

  // --- teams ---
  const teams = useQuery({ queryKey: ["admin-teams"], queryFn: () => get<Page<AdminTeam>>("/admin/teams"), enabled: can("admin:teams") });
  const [teamForm, setTeamForm] = useState({ name: "", team_type: "TRANSFER", station_id: "" });
  const createTeam = useMutation({
    mutationFn: () => post(`/admin/teams`, {
      name: teamForm.name, team_type: teamForm.team_type,
      station_id: teamForm.station_id || stations[0]?.id,
      organisation_id: me!.organisation_id,
    }),
    onSuccess: () => { setNote("team created"); setTeamForm({ name: "", team_type: "TRANSFER", station_id: "" }); qc.invalidateQueries({ queryKey: ["admin-teams"] }); setTimeout(() => setNote(null), 3000); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "create failed"),
  });

  if (visible.length === 0) {
    return <div className="p-4 text-sm text-[var(--muted)]">Admin capabilities required.</div>;
  }

  const cfg = config.data;

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center gap-1">
        <h1 className="mr-3 text-sm font-semibold tracking-wide text-[var(--muted)]">ADMIN</h1>
        {visible.map(([t]) => (
          <button key={t} onClick={() => setTab(t)} className={`rounded px-3 py-1 text-xs font-medium ${tab === t ? "bg-[var(--hover)]" : "text-[var(--muted)] hover:bg-[var(--hover)]"}`}>{t}</button>
        ))}
        {note && <span className="ml-auto text-xs text-emerald-400">{note}</span>}
        {err && <span className="ml-auto text-xs text-[var(--critical)]">{err}</span>}
      </div>

      {tab === "stations" && (
        <Panel title="STATION CONFIG">
          <div className="mb-3 flex items-center gap-2">
            <select value={stationId} onChange={(e) => { setStationId(e.target.value); setCfgForm({ min_connection_time_min: "", bag_cutoff_before_dep_min: "" }); }} className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
              <option value="">— pick station —</option>
              {stations.map((s) => <option key={s.id} value={s.id}>{s.airport_code} · {s.name}</option>)}
            </select>
          </div>
          {cfg && (
            <div className="grid max-w-md grid-cols-2 gap-3">
              <Field
                label={`min connection (current ${cfg.min_connection_time_min}m)`}
                value={cfgForm.min_connection_time_min}
                onChange={(e) => setCfgForm((f) => ({ ...f, min_connection_time_min: e.target.value }))}
                placeholder={String(cfg.min_connection_time_min)}
              />
              <Field
                label={`bag cutoff before dep (current ${cfg.bag_cutoff_before_dep_min}m)`}
                value={cfgForm.bag_cutoff_before_dep_min}
                onChange={(e) => setCfgForm((f) => ({ ...f, bag_cutoff_before_dep_min: e.target.value }))}
                placeholder={String(cfg.bag_cutoff_before_dep_min)}
              />
              <div className="col-span-2">
                <details className="text-xs text-[var(--muted)]">
                  <summary className="cursor-pointer">milestone windows + thresholds + escalation (JSON)</summary>
                  <pre className="mt-1 max-h-40 overflow-auto rounded border border-[var(--border)] bg-[var(--bg)] p-2 font-mono text-[10px]">
                    {JSON.stringify({ transfer_milestone_windows: cfg.transfer_milestone_windows, risk_thresholds: cfg.risk_thresholds, escalation_policy: cfg.escalation_policy }, null, 1)}
                  </pre>
                </details>
              </div>
              <button onClick={() => saveConfig.mutate()} disabled={saveConfig.isPending || (!cfgForm.min_connection_time_min && !cfgForm.bag_cutoff_before_dep_min)} className="rounded bg-[var(--medium)]/20 px-3 py-1 text-xs font-medium text-[var(--medium)] disabled:opacity-40">
                save config
              </button>
            </div>
          )}
        </Panel>
      )}

      {tab === "sources" && (
        <>
          <Panel title="REGISTERED SOURCES">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-[var(--muted)]">{["name", "type", "status"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {(adminSources.data?.items ?? []).map((s) => (
                  <tr key={s.id} className="border-t border-[var(--border)]">
                    <td className="px-2 py-1.5 font-mono">{s.name}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{s.source_type}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{s.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title="REGISTER SOURCE">
            <div className="flex max-w-lg gap-2">
              <Field label="name" value={srcForm.name} onChange={(e) => setSrcForm((f) => ({ ...f, name: e.target.value }))} />
              <label className="block space-y-0.5">
                <span className="text-[10px] text-[var(--muted)]">type</span>
                <select value={srcForm.source_type} onChange={(e) => setSrcForm((f) => ({ ...f, source_type: e.target.value }))} className="w-36 rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  {["BHS", "BRS", "FLIGHT_PROVIDER", "HANDLER_TASK", "MANUAL", "OTHER"].map((t) => <option key={t}>{t}</option>)}
                </select>
              </label>
              <button onClick={() => createSource.mutate()} disabled={!srcForm.name || createSource.isPending} className="self-end rounded bg-[var(--medium)]/20 px-3 py-1 text-xs font-medium text-[var(--medium)] disabled:opacity-40">
                register
              </button>
            </div>
            {newToken && (
              <div className="mt-3 rounded border border-[var(--high)]/40 bg-[var(--high)]/10 p-2">
                <div className="text-[10px] font-semibold text-[var(--high)]">token shown once — store it now:</div>
                <code className="mt-1 block select-all break-all font-mono text-xs">{newToken}</code>
                <button onClick={() => setNewToken(null)} className="mt-1 text-[10px] text-[var(--muted)] hover:underline">dismiss</button>
              </div>
            )}
          </Panel>
        </>
      )}

      {tab === "users" && (
        <>
          <Panel title="USERS">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-[var(--muted)]">{["email", "name", "status", "roles"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {(users.data?.items ?? []).map((u) => (
                  <tr key={u.id} className="border-t border-[var(--border)]">
                    <td className="px-2 py-1.5 font-mono">{u.email}</td>
                    <td className="px-2 py-1.5">{u.display_name}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{u.status}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px] text-[var(--muted)]">
                      {u.roles.map((r) => `${r.role}${r.scope_station_id ? `@${code(r.scope_station_id)}` : ""}`).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title="CREATE USER">
            <div className="grid max-w-2xl grid-cols-4 gap-2">
              <Field label="email" value={userForm.email} onChange={(e) => setUserForm((f) => ({ ...f, email: e.target.value }))} />
              <Field label="display name" value={userForm.display_name} onChange={(e) => setUserForm((f) => ({ ...f, display_name: e.target.value }))} />
              <Field label="password" type="password" value={userForm.password} onChange={(e) => setUserForm((f) => ({ ...f, password: e.target.value }))} />
              <label className="block space-y-0.5">
                <span className="text-[10px] text-[var(--muted)]">role</span>
                <select value={userForm.role} onChange={(e) => setUserForm((f) => ({ ...f, role: e.target.value }))} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  {["TRANSFER_AGENT", "CONTROLLER", "SUPERVISOR", "VIEWER", "ADMIN"].map((r) => <option key={r}>{r}</option>)}
                </select>
              </label>
            </div>
            <label className="mt-2 flex items-center gap-1.5 text-xs text-[var(--muted)]">
              station scope
              <select value={stationId} onChange={(e) => setStationId(e.target.value)} className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                <option value="">all stations</option>
                {stations.map((s) => <option key={s.id} value={s.id}>{s.airport_code}</option>)}
              </select>
            </label>
            <button onClick={() => createUser.mutate()} disabled={!userForm.email || !userForm.password || createUser.isPending} className="mt-2 rounded bg-[var(--medium)]/20 px-3 py-1 text-xs font-medium text-[var(--medium)] disabled:opacity-40">
              create user
            </button>
          </Panel>
        </>
      )}

      {tab === "teams" && (
        <>
          <Panel title="TEAMS">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-[var(--muted)]">{["name", "type", "station", "members", "status"].map((h) => <th key={h} className="px-2 py-1 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {(teams.data?.items ?? []).map((t) => (
                  <tr key={t.id} className="border-t border-[var(--border)]">
                    <td className="px-2 py-1.5 font-mono">{t.name}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{t.team_type}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{code(t.station_id)}</td>
                    <td className="px-2 py-1.5 font-mono tabular">{t.members}</td>
                    <td className="px-2 py-1.5 font-mono text-[10px]">{t.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title="CREATE TEAM">
            <div className="flex max-w-xl gap-2">
              <Field label="name" value={teamForm.name} onChange={(e) => setTeamForm((f) => ({ ...f, name: e.target.value }))} />
              <label className="block space-y-0.5">
                <span className="text-[10px] text-[var(--muted)]">type</span>
                <select value={teamForm.team_type} onChange={(e) => setTeamForm((f) => ({ ...f, team_type: e.target.value }))} className="w-36 rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  {["TRANSFER", "SUPERVISION", "CONTROL"].map((t) => <option key={t}>{t}</option>)}
                </select>
              </label>
              <label className="block space-y-0.5">
                <span className="text-[10px] text-[var(--muted)]">station</span>
                <select value={teamForm.station_id} onChange={(e) => setTeamForm((f) => ({ ...f, station_id: e.target.value }))} className="w-28 rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  {stations.map((s) => <option key={s.id} value={s.id}>{s.airport_code}</option>)}
                </select>
              </label>
              <button onClick={() => createTeam.mutate()} disabled={!teamForm.name || createTeam.isPending} className="self-end rounded bg-[var(--medium)]/20 px-3 py-1 text-xs font-medium text-[var(--medium)] disabled:opacity-40">
                create
              </button>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
