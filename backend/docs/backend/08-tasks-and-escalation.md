# 08 — Task Assignment & Escalation

Establishes clear operational ownership (spec Module F).

## 1. Task model

`RecoveryTask` (fields in 02 §6). Status machine:

```
PENDING ──▶ ASSIGNED ──▶ ACKNOWLEDGED ──▶ IN_PROGRESS ──▶ COMPLETED
   │           │              │               │
   │           └──overdue─────┴───────────────┴──▶ ESCALATED
   └─▶ CANCELLED (case cancelled / task waived)
```

| Transition | Actor | Guard |
|-----------|-------|-------|
| PENDING → ASSIGNED | system (playbook) or controller | team in case's permitted set |
| ASSIGNED → ACKNOWLEDGED | assignee | before `acknowledge_by_at` |
| ACKNOWLEDGED → IN_PROGRESS | assignee | first progress update implicit |
| → COMPLETED | assignee | `completion_note` required; evidence event optional except `CONFIRM_LOADING` which requires `completion_evidence_event_id` |
| → ESCALATED | sweeper or supervisor | reason recorded |
| → CANCELLED | system/controller | case cancelled or step not applicable |

## 2. Playbooks

Per-station JSON (`playbook.definition`) mapping `(risk_category,
feasibility)` → ordered task templates:

```json
{
  "on_case_open": [
    {"task_type": "INVESTIGATE_LAST_EVENT", "team_type": "TRANSFER_BAGGAGE",
     "ack_within_min": 5, "due_min_before_cutoff": 20},
    {"task_type": "VERIFY_SOURCE_RECORD", "team_type": "SUPERVISION",
     "ack_within_min": 10}
  ],
  "on_unrecoverable": [
    {"task_type": "ALTERNATIVE_RECOVERY", "team_type": "OPS_CONTROL",
     "ack_within_min": 5}
  ]
}
```

Task creation derives deadlines: `acknowledge_by_at = now +
ack_within_min`; `due_at = min(cutoff − due_min_before_cutoff, now + 30m)`.

## 3. Assignment rules

- Assign to a `team` (org + station + `team_type` match), optionally a
  specific `user`.
- Reassignment allowed by Controller/Supervisor with mandatory `reason`
  (recorded in `case_event`).
- Unassigned is an explicit, visible state — never silently orphaned
  (spec demo criteria).
- Guards: only users scoped to the task's org/station/area can accept;
  `ASSIGN` capability required to assign (see 10 matrix).

## 4. Escalation sweeper

Worker job, 30s cadence, Redis lock:

1. Tasks past `acknowledge_by_at` in `ASSIGNED` → `ESCALATED`,
   notify team supervisor, bump case to `ESCALATED` if not already.
2. Tasks past `due_at` incomplete → `ESCALATED` + notify controller.
3. Cases past `review_deadline_at` still `OPEN` → re-prioritise +
   controller notification.
4. Cases within 15m of cut-off unresolved → `P1` bump + broadcast.
5. `AWAITING_VERIFICATION` cases: if flight `DEPARTED` and no evidence →
   `MISSED_CONNECTION`.

Every auto-transition writes `case_event` (`actor_type=SYSTEM`), audit
record, outbox event.

## 5. Notifications

`notification` row per dispatch; channels pluggable:

| Channel | MVP |
|---------|-----|
| `SSE` | in-app realtime banner (always on) |
| `LOG` | structured log (default external channel) |
| `WEBHOOK` | POST to configured URL (optional, per org) |

Recipients resolved by role+scope: assignee → team supervisors → station
controllers → org admins (escalation chain order).

## 6. Permissions quick map (full matrix in 10)

| Action | Roles |
|--------|-------|
| Create task | Controller, Supervisor (team scope), Admin |
| Accept/complete | Assignee or team member |
| Reassign | Controller, Supervisor (own teams), Admin |
| Close restricted task | per org policy; enforced by role guard |
| Escalate manually | Controller, Supervisor |

## 7. Handler-system mirror

`HANDLING_TASK_*` canonical events from external handler systems update
linked `recovery_task` rows (`attributes.external_task_id` mapping) so a
handler working in their own system still progresses the BagFlow case.
