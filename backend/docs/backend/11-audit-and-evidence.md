# 11 — Audit & Operational Evidence

Every consequential change is recorded so an operator can reconstruct
*who did what, on what evidence, under which rule/model version* (spec
Module I).

## 1. audit_record schema

| Column | Content |
|--------|---------|
| id | uuid |
| actor_type | `USER` \| `SYSTEM` \| `RULE` \| `SOURCE` |
| actor_id | user id / source id / `risk-engine` etc. |
| action | e.g. `CASE_ASSIGNED`, `CASE_STATUS_CHANGED`, `ASSESSMENT_CREATED` |
| entity_type / entity_id | target |
| before_state / after_state | jsonb snapshots of changed fields only |
| reason | user-supplied or rule-derived, nullable for pure system steps |
| correlation_id | request/event lineage |
| created_at | |

## 2. What must be audited

- Every case/task status transition, assignment, escalation, resolution.
- Every `connection_assessment` creation (factors + rule/model version
  embedded, so decisions are replayable).
- Recommendation shown to a user (`action = RECOMMENDATION_SHOWN`).
- Auth events: login, lockout, token reuse detected.
- Admin actions: config changes, quarantine reprocess, journey rebuilds.
- Ingestion anomalies: quarantine decisions, duplicate storms.

## 3. Guarantees

- **Append-only:** DB role for the app has `INSERT`/`SELECT` only on
  `audit_record`; no UPDATE/DELETE. Enforced at both service and DB level.
- **Transactional:** audit writes share the transaction with the state
  change — no committed change without its record.
- **Retention:** configurable per org (`audit.retention_days`, default
  365). Deletion jobs are themselves audited.
- **Access:** scoped per 10; raw payload access (object store) is a
  separate, logged permission.

## 4. Evidence model for verification

`RECOVERED` requires `verification_event_id` → a `canonical_event` that
is: (a) `confidence = SOURCE_CONFIRMED`, (b) from a source of type
`BRS`/`BHS`/`DCS`/`SYNTHETIC`, (c) type `BAG_LOADING_CONFIRMED` or
`BAG_RECOVERY_CONFIRMED`, (d) matching journey's outbound flight.

Mismatch on any check → `409` with `error.code = EVIDENCE_INVALID`.

## 5. Case timeline vs audit

Two views over the same truth:

- `case_event` — operator-facing narrative ("assigned to Transfer Team 2,
  escalated due to ack timeout").
- `audit_record` — forensic record (before/after, actor, correlation).

The case-workspace audit tab renders `case_event`; the admin audit search
renders `audit_record`.

## 6. Replay support

Because raw events + canonical events + assessments are all immutable,
any case's evidence trail can be re-derived: query events by journey,
assessments by journey, audit by entity. `POST /admin/journeys/rebuild`
re-runs projection without touching history.
