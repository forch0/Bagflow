"use client";

import { Suspense, use, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { ApiError, get, idemKey, post } from "@/lib/api";
import { countdown, rel, utc, utcDateTime } from "@/lib/format";
import { useAuth } from "@/lib/auth";
import type { CaseDetail, CaseEvent, Page, TaskItem } from "@/lib/types";
import { ConfidenceDot, PriorityChip, RiskBadge, StatusChip } from "@/components/ops";

const RESOLUTIONS = [
  ["LOADED_ON_FLIGHT", "Loaded on flight"],
  ["ALTERNATIVE_RECOVERY", "Alternative recovery"],
  ["MISSED_CONNECTION", "Missed connection"],
  ["FALSE_ALARM", "False alarm"],
  ["CANCELLED", "Cancelled"],
] as const;

const VERB_CAP: Record<string, string> = {
  acknowledge: "cases:view",
  assign: "cases:assign",
  escalate: "cases:escalate",
  resolve: "cases:resolve",
  verify: "cases:verify",
};

// verb enabled by status (mirrors engine._TRANSITIONS surface)
function verbEnabled(status: string, verb: string): boolean {
  const live = !["RECOVERED", "MISSED_CONNECTION", "CANCELLED", "CLOSED"].includes(status);
  switch (verb) {
    case "acknowledge": return status === "OPEN";
    case "assign": return live;
    case "escalate": return live && status !== "ESCALATED";
    case "resolve": return live && status !== "AWAITING_VERIFICATION";
    case "verify": return status === "AWAITING_VERIFICATION";
    default: return false;
  }
}

function FeedRow({ e }: { e: { ts: string; label: string; actor: string; detail?: string } }) {
  return (
    <div className="relative pl-5">
      <span className="absolute left-0 top-1.5 h-2 w-2 rounded-full border border-[var(--border)] bg-[var(--bg)]" />
      <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
        <span className="font-medium">{e.label}</span>
        <span className="font-mono text-[10px] text-[var(--muted)]">{e.actor}</span>
        <span className="ml-auto font-mono text-[10px] tabular text-[var(--muted)]" title={utcDateTime(e.ts)}>
          {utc(e.ts)} · {rel(e.ts)}
        </span>
      </div>
      {e.detail && <div className="mt-0.5 whitespace-pre-wrap text-xs text-[var(--muted)]">{e.detail}</div>}
    </div>
  );
}

export default function CasePage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense>
      <CaseInner params={params} />
    </Suspense>
  );
}

function CaseInner({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can, me } = useAuth();
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["case", id], queryFn: () => get<CaseDetail>(`/recovery-cases/${id}`) });
  const events = useQuery({ queryKey: ["case-events", id], queryFn: () => get<Page<CaseEvent>>(`/recovery-cases/${id}/events`) });
  const teams = useQuery({ queryKey: ["teams"], queryFn: () => get<Page<{ id: string; name: string }>>("/teams") });

  const [action, setAction] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [teamId, setTeamId] = useState("");
  const [toMe, setToMe] = useState(false);
  const [resolution, setResolution] = useState("LOADED_ON_FLIGHT");
  const [note, setNote] = useState("");
  const [eventId, setEventId] = useState("");
  const [comment, setComment] = useState("");
  const [newTask, setNewTask] = useState("");
  const [newTaskTeam, setNewTaskTeam] = useState("");
  const [taskNote, setTaskNote] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["case", id] });
    qc.invalidateQueries({ queryKey: ["case-events", id] });
    qc.invalidateQueries({ queryKey: ["cases"] });
  };

  const verb = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: Record<string, unknown> }) =>
      post(`/recovery-cases/${id}/${name}`, body, { "Idempotency-Key": idemKey(`${name}-${id}`) }),
    onSuccess: () => { invalidate(); setAction(null); setReason(""); setNote(""); setErr(null); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "Action failed"),
  });

  const taskOp = useMutation({
    mutationFn: ({ taskId, op, body }: { taskId: string; op: string; body?: Record<string, unknown> }) =>
      post(`/tasks/${taskId}/${op}`, body, { "Idempotency-Key": idemKey(`task-${op}-${taskId}`) }),
    onSuccess: invalidate,
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "Task action failed"),
  });

  const createTask = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      post(`/tasks`, body, { "Idempotency-Key": idemKey(`task-new-${id}`) }),
    onSuccess: () => { invalidate(); setNewTask(""); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "Task create failed"),
  });

  const addComment = useMutation({
    mutationFn: (body: string) =>
      post(`/recovery-cases/${id}/comments`, { body }, { "Idempotency-Key": idemKey(`comment-${id}`) }),
    onSuccess: () => { invalidate(); setComment(""); },
    onError: (e) => setErr(e instanceof ApiError ? (e.detail ?? e.title) : "Comment failed"),
  });

  const feed = useMemo(() => {
    const rows: { ts: string; label: string; actor: string; detail?: string }[] = [];
    for (const e of events.data?.items ?? []) {
      rows.push({
        ts: e.created_at,
        label: e.event_kind.replace(/_/g, " ").toLowerCase(),
        actor: `${e.actor_type.toLowerCase()}:${e.actor_id.slice(0, 12)}`,
        detail: e.detail ? JSON.stringify(e.detail) : undefined,
      });
    }
    for (const c of detail.data?.comments ?? []) {
      rows.push({ ts: c.created_at, label: "comment", actor: c.author_user_id.slice(0, 8), detail: c.body });
    }
    return rows.sort((a, b) => a.ts.localeCompare(b.ts));
  }, [events.data, detail.data]);

  if (detail.isPending) return <div className="p-4 text-sm text-[var(--muted)]">Loading case…</div>;
  if (detail.isError || !detail.data) return <div className="p-4 text-sm text-[var(--critical)]">Case not found.</div>;
  const c = detail.data;
  const cd = countdown(c.review_deadline_at);
  const terminal = ["RECOVERED", "MISSED_CONNECTION", "CANCELLED", "CLOSED"].includes(c.status);

  const VERBS: { name: string; label: string }[] = [
    { name: "acknowledge", label: "Acknowledge" },
    { name: "assign", label: "Assign" },
    { name: "escalate", label: "Escalate" },
    { name: "resolve", label: "Resolve" },
    { name: "verify", label: "Verify" },
  ];

  const submitAction = () => {
    if (action === "acknowledge") verb.mutate({ name: "acknowledge" });
    else if (action === "assign")
      verb.mutate({
        name: "assign",
        body: { team_id: teamId || null, user_id: toMe ? me!.id : null, reason },
      });
    else if (action === "escalate") verb.mutate({ name: "escalate", body: { reason } });
    else if (action === "resolve") verb.mutate({ name: "resolve", body: { resolution_code: resolution, note: note || null } });
    else if (action === "verify") verb.mutate({ name: "verify", body: { event_id: eventId } });
  };

  return (
    <div className="grid grid-cols-[300px_1fr] gap-4 p-4">
      <aside className="space-y-3">
        <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
          <div className="mb-1 flex items-center gap-2">
            <span className="font-mono text-sm font-semibold">{c.case_number}</span>
            <PriorityChip value={c.priority} />
          </div>
          <div className="flex items-center gap-2 text-xs">
            <StatusChip value={c.status} />
            <span className={`font-mono tabular ${cd.overdue ? "text-[var(--critical)]" : cd.minutes < 15 ? "text-[var(--high)]" : "text-[var(--muted)]"}`}>
              {cd.label}
            </span>
          </div>
          <div className="mt-2 space-y-1 font-mono text-[10px] tabular text-[var(--muted)]">
            <div>opened {utc(c.opened_at)}</div>
            {c.acknowledged_at && <div>acked {utc(c.acknowledged_at)}</div>}
            {c.resolved_at && <div>resolved {utc(c.resolved_at)}</div>}
            {c.resolution_code && <div className="text-[var(--high)]">{c.resolution_code}</div>}
          </div>
          {!terminal && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {VERBS.map((v) => (
                <button
                  key={v.name}
                  disabled={!verbEnabled(c.status, v.name) || !can(VERB_CAP[v.name])}
                  onClick={() => setAction(action === v.name ? null : v.name)}
                  className={`rounded border px-2 py-1 text-xs font-medium disabled:opacity-30 ${
                    action === v.name
                      ? "border-[var(--medium)] bg-[var(--medium)]/20 text-[var(--medium)]"
                      : "border-[var(--border)] text-foreground hover:bg-[var(--hover)]"
                  }`}
                >
                  {v.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {action && (
          <div className="space-y-2 rounded border border-[var(--medium)]/40 bg-[var(--panel)] p-3">
            <div className="text-xs font-semibold uppercase tracking-wide text-[var(--medium)]">{action}</div>
            {action === "assign" && (
              <>
                <select value={teamId} onChange={(e) => setTeamId(e.target.value)} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  <option value="">— team —</option>
                  {(teams.data?.items ?? []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>
                <label className="flex items-center gap-1.5 text-xs text-[var(--muted)]">
                  <input type="checkbox" checked={toMe} onChange={(e) => setToMe(e.target.checked)} /> assign to me
                </label>
              </>
            )}
            {(action === "assign" || action === "escalate") && (
              <input
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="reason (required)"
                className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 text-xs outline-none focus:border-[var(--medium)]"
              />
            )}
            {action === "resolve" && (
              <>
                <select value={resolution} onChange={(e) => setResolution(e.target.value)} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                  {RESOLUTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <input
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="note (optional)"
                  className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 text-xs outline-none focus:border-[var(--medium)]"
                />
              </>
            )}
            {action === "verify" && (
              <input
                value={eventId}
                onChange={(e) => setEventId(e.target.value)}
                placeholder="verification event_id (UUID)"
                className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1 font-mono text-xs outline-none focus:border-[var(--medium)]"
              />
            )}
            <button
              onClick={submitAction}
              disabled={verb.isPending || (["assign", "escalate"].includes(action) && !reason) || (action === "verify" && !eventId)}
              className="w-full rounded bg-[var(--medium)]/20 py-1 text-xs font-medium text-[var(--medium)] hover:bg-[var(--medium)]/30 disabled:opacity-40"
            >
              {verb.isPending ? "…" : `confirm ${action}`}
            </button>
          </div>
        )}
        {err && <div className="rounded border border-[var(--critical)]/40 bg-[var(--critical)]/10 p-2 text-xs text-[var(--critical)]">{err}</div>}

        <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
          <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">JOURNEY</div>
          <Link href={`/bags/${c.journey.bag_id}`} className="font-mono text-sm text-[var(--medium)] hover:underline">
            {c.journey.bag_tag_reference ?? "bag"}
          </Link>
          <div className="mt-1 flex items-center gap-2 text-xs">
            <StatusChip value={c.journey.status} />
            <span className="text-[var(--muted)]">{c.journey.data_quality}</span>
          </div>
          {c.journey.quality_flags.map((f) => (
            <div key={f} className="mt-1 rounded bg-[var(--critical)]/10 px-1.5 py-0.5 text-[10px] text-[var(--critical)]">{f}</div>
          ))}
        </div>

        {c.latest_assessment && (
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-semibold tracking-wide text-[var(--muted)]">WHY FLAGGED</span>
              <RiskBadge category={c.latest_assessment.risk_category} score={c.latest_assessment.risk_score} />
            </div>
            {c.latest_assessment.contributing_factors.map((f) => (
              <div key={f.code} className="mb-1.5 text-xs">
                <span className="font-mono text-[10px] text-[var(--high)]">+{f.weight}</span>{" "}
                <span className="text-foreground">{f.detail}</span>
              </div>
            ))}
            <div className="mt-1 text-[10px] text-[var(--muted)]">
              confidence <ConfidenceDot value={c.latest_assessment.data_confidence} /> · assessed {rel(c.latest_assessment.assessed_at)}
            </div>
          </div>
        )}

        {c.recommended_next_steps.length > 0 && (
          <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
            <div className="mb-2 text-xs font-semibold tracking-wide text-[var(--muted)]">NEXT STEPS</div>
            {c.recommended_next_steps.map((s) => (
              <div key={s.code} className="mb-1.5 text-xs">
                <div className="text-foreground">{s.label}</div>
                {s.required_role && <div className="text-[10px] text-[var(--muted)]">requires {s.required_role}</div>}
              </div>
            ))}
          </div>
        )}

        <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-3">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-semibold tracking-wide text-[var(--muted)]">TASKS ({c.tasks.length})</span>
            {can("tasks:create") && !terminal && (
              <button onClick={() => setAction(action === "task" ? null : "task")} className="text-[var(--medium)] hover:underline">+ new</button>
            )}
          </div>
          {action === "task" && (
            <div className="mb-2 space-y-1.5 rounded border border-[var(--medium)]/40 p-2">
              <select value={newTask} onChange={(e) => setNewTask(e.target.value)} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                <option value="">— task type —</option>
                {["INVESTIGATE_LAST_EVENT", "VERIFY_SOURCE_RECORD", "LOCATE_BAG", "CONFIRM_LOADING", "ESCALATION_REVIEW", "ALTERNATIVE_RECOVERY"].map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
              <select value={newTaskTeam} onChange={(e) => setNewTaskTeam(e.target.value)} className="w-full rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-1 text-xs">
                <option value="">— team —</option>
                {(teams.data?.items ?? []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
              <button
                onClick={() => createTask.mutate({ recovery_case_id: id, task_type: newTask, team_id: newTaskTeam || null })}
                disabled={!newTask || createTask.isPending}
                className="w-full rounded bg-[var(--medium)]/20 py-1 text-xs font-medium text-[var(--medium)] disabled:opacity-40"
              >
                create task
              </button>
            </div>
          )}
          {c.tasks.map((t: TaskItem) => {
            const td = countdown(t.due_at);
            const act = countdown(t.acknowledge_by_at);
            const open = !["COMPLETED", "CANCELLED"].includes(t.status);
            return (
              <div key={t.id} className="mb-1.5 rounded border border-[var(--border)] px-2 py-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono">{t.task_type}</span>
                  <StatusChip value={t.status} />
                </div>
                <div className={`mt-0.5 font-mono text-[10px] tabular ${td.overdue ? "text-[var(--critical)]" : "text-[var(--muted)]"}`}>
                  due {td.label}
                  {t.status === "ASSIGNED" && ` · ack ${act.label}`}
                </div>
                {open && can("tasks:update") && (
                  <div className="mt-1 flex flex-wrap items-center gap-1">
                    {t.status === "ASSIGNED" && (
                      <button onClick={() => taskOp.mutate({ taskId: t.id, op: "accept" })} className="rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] hover:bg-[var(--hover)]">accept</button>
                    )}
                    {t.status === "ACKNOWLEDGED" && (
                      <button onClick={() => taskOp.mutate({ taskId: t.id, op: "start" })} className="rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] hover:bg-[var(--hover)]">start</button>
                    )}
                    {["ACKNOWLEDGED", "IN_PROGRESS"].includes(t.status) && (
                      <>
                        <input
                          value={taskNote[t.id] ?? ""}
                          onChange={(e) => setTaskNote((m) => ({ ...m, [t.id]: e.target.value }))}
                          placeholder="completion note"
                          className="min-w-0 flex-1 rounded border border-[var(--border)] bg-transparent px-1.5 py-0.5 text-[10px] outline-none"
                        />
                        <button
                          onClick={() => taskOp.mutate({ taskId: t.id, op: "complete", body: { note: taskNote[t.id] ?? "" } })}
                          disabled={!(taskNote[t.id] ?? "").trim()}
                          className="rounded border border-emerald-400/40 px-1.5 py-0.5 text-[10px] text-emerald-400 disabled:opacity-40"
                        >
                          complete
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </aside>

      <div>
        <h2 className="mb-3 text-xs font-semibold tracking-wide text-[var(--muted)]">ACTIVITY</h2>
        <div className="ml-1 space-y-4 border-l border-[var(--border)]">
          {feed.map((e, i) => <FeedRow key={i} e={e} />)}
          {feed.length === 0 && <p className="pl-5 text-xs text-[var(--muted)]">No activity yet.</p>}
        </div>

        {can("cases:comment") && !terminal && (
          <div className="mt-4 border-t border-[var(--border)] pt-3">
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Add a comment… (handoff notes, findings, what you did)"
              rows={3}
              className="w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2 text-xs outline-none focus:border-[var(--medium)]"
            />
            <button
              onClick={() => addComment.mutate(comment)}
              disabled={!comment.trim() || addComment.isPending}
              className="mt-1 rounded bg-[var(--medium)]/20 px-3 py-1 text-xs font-medium text-[var(--medium)] hover:bg-[var(--medium)]/30 disabled:opacity-40"
            >
              {addComment.isPending ? "…" : "comment"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
