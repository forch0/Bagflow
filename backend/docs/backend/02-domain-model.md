# 02 — Domain Model

Entity definitions, fields, relationships and invariants. Column types are
PostgreSQL. All PKs are `uuid` (UUIDv7). All timestamps are `timestamptz`
(UTC). Every table gets `created_at`; mutable tables get `updated_at`.

## 1. Entity relationship map

```
Organisation ─┬─ User ── UserRole
              └─ Team ── TeamMembership

Station ──── Flight (origin/destination)

SourceSystem ── RawEvent ── CanonicalEvent
                        │
Bag ── BagJourney ──────┤  (events hang off journey via bag_id + flight ctx)
        │  │            │
        │  └─ ConnectionAssessment
        │           │
        │           └─ RecoveryCase ── RecoveryTask
        │                    │           │
        │                    ├─ CaseComment / EvidenceLink
        │                    └─ CaseEvent (case timeline)
        │
AuditRecord (actor, entity, before/after)
OutboxEvent, IdempotencyKey, Notification, PlaybookConfig
```

## 2. Identity & tenancy

### organisation

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| name | text | |
| organisation_type | enum | `AIRLINE`, `AIRPORT_OPERATOR`, `GROUND_HANDLER`, `PLATFORM_ADMIN` |
| status | enum | `ACTIVE`, `SUSPENDED` |

### station

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| airport_code | char(3) | IATA, unique |
| name | text | |
| timezone | text | IANA tz, for local display + station process windows |
| status | enum | `ACTIVE`, `INACTIVE` |

### user

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| organisation_id | uuid FK | |
| email | citext unique | |
| display_name | text | |
| password_hash | text | nullable once SSO arrives |
| status | enum | `ACTIVE`, `DISABLED` |

### user_role

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | uuid FK | |
| role | enum | `CONTROLLER`, `TRANSFER_AGENT`, `HANDLER_SUPERVISOR`, `STATION_OPS_MANAGER`, `ANALYST`, `ADMIN` |
| scope_station_id | uuid FK null | null = all stations in org |
| scope_area | text null | e.g. `TERMINAL_2`, `TRANSFER_ZONE` |

Unique `(user_id, role, scope_station_id, scope_area)`.

### team

`id`, `organisation_id`, `station_id`, `name`, `team_type`
(`TRANSFER_BAGGAGE`, `RAMP`, `SUPERVISION`, `OPS_CONTROL`), `status`.

### team_membership

`team_id`, `user_id`, `is_supervisor bool`. Unique pair.

## 3. Flight context

### flight

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| flight_number | text | e.g. `BA081`; index with departure date |
| operating_carrier | text | |
| origin_station_id | uuid FK | |
| destination_station_id | uuid FK | |
| scheduled_departure_at | timestamptz | |
| estimated_departure_at | timestamptz null | |
| actual_departure_at | timestamptz null | |
| scheduled_arrival_at | timestamptz null | |
| estimated_arrival_at | timestamptz null | |
| actual_arrival_at | timestamptz null | |
| flight_status | enum | `SCHEDULED`, `DELAYED`, `BOARDING`, `DEPARTED`, `CANCELLED`, `DIVERTED` |
| baggage_cutoff_at | timestamptz | computed: ETD − station cutoff rule |
| version | int | optimistic locking on schedule changes |

### station_process_config

Per-station operational parameters the risk engine reads:

| Column | Type | Notes |
|--------|------|-------|
| station_id | uuid FK | |
| min_connection_time_min | int | MCT |
| bag_cutoff_before_dep_min | int | bags must be confirmed loaded by ETD − this |
| transfer_milestone_windows | jsonb | expected minutes per milestone (see 05) |
| risk_thresholds | jsonb | score → category cut points + case-open threshold |
| escalation_policy | jsonb | ack deadline, overdue rules, escalation chain |
| version | int | |

## 4. Baggage core

### bag

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| bag_tag_reference | text unique | **sensitive operational identifier** — masked in logs |
| journey_reference | text null | pseudonymous pax journey ref; never a name |
| origin_station_id | uuid FK | |
| final_destination | text | airport code |
| created_at | timestamptz | |

### bag_journey

One row per bag per connection. In MVP, one connection per bag.

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| bag_id | uuid FK | |
| inbound_flight_id | uuid FK | |
| outbound_flight_id | uuid FK | |
| transfer_station_id | uuid FK | |
| journey_status | enum | `EXPECTED`, `IN_PROGRESS`, `AT_RISK`, `RECOVERED`, `MISSED`, `CLOSED` |
| last_confirmed_event_id | uuid FK null | denormalised pointer |
| expected_next_event_type | enum null | |
| data_quality | enum | `GOOD`, `DEGRADED`, `POOR` |
| opened_at / closed_at | timestamptz | |

Unique `(bag_id, inbound_flight_id, outbound_flight_id)`.

## 5. Events (see 03 for payloads)

### source_system

`id`, `organisation_id`, `name`, `source_type` (`BRS`, `BHS`, `DCS`,
`FLIGHT_PROVIDER`, `HANDLER_TASK`, `MANUAL`, `SYNTHETIC`), `status`,
`last_event_at`, `config jsonb`.

### raw_event

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| source_system_id | uuid FK | |
| source_event_id | text | unique with source |
| received_at | timestamptz | |
| payload_object_key | text | S3 key |
| validation_status | enum | `ACCEPTED`, `QUARANTINED` |
| quarantine_reason | text null | |

Unique `(source_system_id, source_event_id)` — dedup key.

### canonical_event

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| raw_event_id | uuid FK | |
| bag_journey_id | uuid FK null | linked during projection |
| bag_id | uuid FK null | |
| event_type | enum | list in 03 |
| event_time | timestamptz | when it happened |
| ingested_at | timestamptz | when we learned it |
| station_id | uuid FK | |
| flight_id | uuid FK null | |
| location_reference | text null | |
| confidence | enum | `SOURCE_CONFIRMED`, `INFERRED`, `UNKNOWN` |
| supersedes_event_id | uuid FK null | correction chain |
| is_correction | bool | |
| attributes | jsonb | per-type extras |
| schema_version | text | |

Indexes: `(bag_journey_id, event_time)`, `(flight_id, event_time)`,
`(event_type, event_time)`.

## 6. Risk & recovery

### connection_assessment (immutable, append-only)

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| bag_journey_id | uuid FK | |
| risk_score | int 0–100 | |
| risk_category | enum | `LOW`, `ELEVATED`, `HIGH`, `CRITICAL` |
| estimated_miss_probability | numeric null | **stays NULL until calibrated model** |
| data_confidence | enum | `HIGH`, `MEDIUM`, `LOW` |
| contributing_factors | jsonb | reason codes + evidence refs |
| assessment_method | enum | `RULES_V1`, `MODEL` |
| model_version | text null | |
| review_deadline_at | timestamptz | |
| assessed_at | timestamptz | |
| trigger | enum | `NEW_EVENT`, `TIME_TICK`, `FLIGHT_UPDATE`, `MANUAL` |

### recovery_case

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| case_number | text unique | human-facing, e.g. `RC-2026-000184` |
| bag_journey_id | uuid FK | |
| connection_assessment_id | uuid FK | assessment that opened it |
| priority | enum | `P1_CRITICAL`, `P2_HIGH`, `P3_MEDIUM`, `P4_LOW` |
| status | enum | state machine in 07 |
| assigned_team_id | uuid FK null | |
| assigned_user_id | uuid FK null | |
| review_deadline_at | timestamptz | |
| opened_at / acknowledged_at / resolved_at | timestamptz null | |
| resolution_code | enum null | `LOADED_ON_FLIGHT`, `ALTERNATIVE_RECOVERY`, `MISSED_CONNECTION`, `FALSE_ALARM`, `CANCELLED` |
| verification_event_id | uuid FK null | authoritative evidence |

Partial unique: at most one non-terminal case per `bag_journey_id`.

### recovery_task

`id`, `recovery_case_id`, `task_type` (enum: `INVESTIGATE_LAST_EVENT`,
`VERIFY_SOURCE_RECORD`, `LOCATE_BAG`, `CONFIRM_LOADING`,
`ESCALATION_REVIEW`, `ALTERNATIVE_RECOVERY`), `playbook_step_ref`,
`assigned_team_id`, `assigned_user_id`, `status` (`PENDING`, `ASSIGNED`,
`ACKNOWLEDGED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `ESCALATED`),
`due_at`, `acknowledge_by_at`, `completed_at`, `completion_evidence_event_id`,
`completion_note`.

### case_comment

`id`, `recovery_case_id`, `author_user_id`, `body`, `created_at`.
Append-only (no update/delete).

### case_event

Case-scoped timeline (distinct from baggage events): `id`,
`recovery_case_id`, `actor_type` (`USER`, `SYSTEM`, `RULE`), `actor_id`,
`event_kind`, `detail jsonb`, `created_at`.

## 7. System tables

- **audit_record** — see 11. `id, actor_type, actor_id, action,
  entity_type, entity_id, before_state jsonb, after_state jsonb, reason,
  correlation_id, created_at`. Append-only.
- **outbox_event** — `id, aggregate_type, aggregate_id, event_type,
  payload jsonb, created_at, published_at null`.
- **idempotency_key** — `key, actor_id, request_hash, response jsonb,
  created_at, expires_at`.
- **notification** — `id, channel, recipient, payload jsonb, status,
  sent_at`.
- **playbook** — `id, station_id, name, version, definition jsonb,
  status`. Configured approved actions per station.

## 8. Invariants (enforced in DB or service layer)

1. `canonical_event` rows are never updated or deleted; corrections are
   new rows with `supersedes_event_id`.
2. `connection_assessment` rows are never updated.
3. `recovery_case.status` transitions only via the state machine in 07.
4. `audit_record` is insert-only (DB role has no UPDATE/DELETE).
5. `bag_tag_reference` never appears in application logs or error bodies.
6. Every `recovery_case`/`recovery_task` state change writes a `case_event`
   and an `audit_record` in the same transaction, plus an `outbox_event`
   for downstream consumers.
7. `scheduled_*` on `flight` never changes after first set; changes go to
   `estimated_*`/`actual_*` and bump `version`.
