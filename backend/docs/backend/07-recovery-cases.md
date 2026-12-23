# 07 — Recovery Case Management

Turns a risk signal into owned, auditable operational work (spec Module D).
The case is the centre of the product: risk creates urgency, the workflow
creates value.

## 1. Case creation

Triggered by the risk engine when `risk_category ≥ threshold` and no
non-terminal case exists for the journey (partial unique index).

Creation transaction (single DB transaction):

1. `INSERT recovery_case` (status `OPEN`, priority from §06.7,
   `review_deadline_at` from assessment).
2. `INSERT case_event` `CASE_OPENED` (actor `RULE`, links assessment id).
3. `INSERT audit_record` (actor `SYSTEM`).
4. `INSERT outbox_event` `CASE_OPENED` → notifications + SSE + analytics.
5. Seed playbook tasks (see 08).

Updating an existing case: new assessments above threshold update
`priority`/`review_deadline_at` via `CASE_REPRIORITISED` event — never a
new case for the same open journey.

## 2. State machine

```
                 ┌──────────────┐
                 │     OPEN     │
                 └──────┬───────┘
                 ack    ▼
                 ┌──────────────┐   task work    ┌──────────────────┐
                 │ ACKNOWLEDGED │───────────────▶│  INVESTIGATING   │
                 └──────┬───────┘                └────────┬─────────┘
                        │ escalation                      │
                        ▼                                 ▼
                 ┌──────────────┐                ┌──────────────────┐
                 │  ESCALATED   │◀───────────────│ ACTION_REQUIRED  │
                 └──────┬───────┘                └────────┬─────────┘
                        │                                 │
                        ▼                    evidence     ▼
                 ┌────────────────────┐   received  ┌──────────────────┐
                 │ AWAITING_VERIFICA- │◀────────────│ (work complete,  │
                 │ TION               │             │  awaiting proof) │
                 └──────┬─────────────┘             └──────────────────┘
                        │
        ┌───────────────┼───────────────────┐
        ▼               ▼                   ▼
   ┌─────────┐   ┌────────────────┐   ┌───────────┐
   │RECOVERED│   │MISSED_CONNECTION│  │ CANCELLED │
   └────┬────┘   └───────┬────────┘   └───────────┘
        ▼                ▼
   ┌─────────────────────────┐
   │         CLOSED          │  (terminal)
   └─────────────────────────┘
```

| From → To | Actor | Guard |
|-----------|-------|-------|
| OPEN → ACKNOWLEDGED | assigned user/team member | within `acknowledge_by_at` else auto-ESCALATED |
| any non-terminal → ESCALATED | system sweep or user | see 08 |
| INVESTIGATING → ACTION_REQUIRED | user | recommended step needs approval |
| any → AWAITING_VERIFICATION | user | claims resolution; awaits evidence |
| AWAITING_VERIFICATION → RECOVERED | **system only** | `BAG_LOADING_CONFIRMED` (or configured alt) |
| AWAITING_VERIFICATION → MISSED_CONNECTION | system | `BAG_CONNECTION_MISSED` or departed+cut-off |
| any non-terminal → CANCELLED | controller/admin | `reason` required (e.g. FALSE_ALARM) |
| RECOVERED/MISSED_CONNECTION/CANCELLED → CLOSED | system/user | after outcome recorded |

**Non-negotiable:** `RECOVERED` is unreachable via user action alone.
Requires `verification_event_id` pointing at an authoritative canonical
event (default `BAG_LOADING_CONFIRMED`; `BAG_RECOVERY_CONFIRMED` for the
alternative path). A controller may mark `resolution_code = FALSE_ALARM`
only via `CANCELLED`.

## 3. Resolution codes

| Code | Set when |
|------|----------|
| `LOADED_ON_FLIGHT` | verified `BAG_LOADING_CONFIRMED` |
| `ALTERNATIVE_RECOVERY` | verified `BAG_RECOVERY_CONFIRMED` |
| `MISSED_CONNECTION` | source outcome event, or flight departed past cut-off without loading evidence |
| `FALSE_ALARM` | cancelled — evidence showed no real risk |
| `CANCELLED` | cancelled — administrative |

## 4. Priority ordering (queue)

Queue sort key (desc): `priority` → `review_deadline_at` asc →
`opened_at` asc. Computed queue columns come from the latest assessment:
risk category, time-to-cut-off, data confidence.

## 5. Recommendations

Case carries `recommended_next_steps` — generated from the playbook for
the case's station + state (spec Module E):

- `verify_last_event`, `check_source_system`, `request_investigation`,
  `escalate_to_supervisor`, `reassess_after_eta`, `verify_loading`,
  `initiate_alternative_recovery`.

Each recommendation: `{code, label, required_role, evidence_refs, action_endpoint}`.
Only actions permitted to the caller's role are executable; all are
traceable to contributing factors.

## 6. Comments & evidence

- `case_comment`: append-only, authored by permitted users.
- `EvidenceLink` (inside `case_event.detail` or comment): canonical event
  ids, raw payload keys (admin-only), external refs.
- Free-text never substitutes for event evidence on verification.

## 7. Flight grouping

Cases on the same outbound flight form a **recovery group** — the flight
detail screen shows them together. A flight disruption (delay/gate change)
re-triggers assessment for all open journeys on that flight.

## 8. SLA clocks

| Clock | Default | Breach |
|-------|---------|--------|
| `acknowledge_by_at` | opened + 5m | auto-ESCALATED + notify supervisor |
| `review_deadline_at` | from assessment | queue highlight + re-prioritise |
| `due_at` per task | playbook | overdue sweep → escalate |

All clock-driven transitions run in the worker **escalation sweeper**
(every 30s, Redis-locked so only one worker sweeps).

## 9. Idempotent commands

`acknowledge`, `assign`, `escalate`, `resolve`, `verify` accept
`Idempotency-Key`. Retrying a transition that already succeeded returns
the current case state with `200` and `"idempotent_replay": true`.
Conflicting retries → `409`.
