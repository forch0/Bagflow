# 01 — Architecture

## 1. Style

**Modular monolith + event-driven workers.** One deployable API process,
plus separate consumer/worker processes that read from the event broker.
We do not start with microservices. The broker provides asynchronous
boundaries inside one codebase with strict module isolation.

```
┌─────────────────────────────── bagflow/ ───────────────────────────────┐
│                                                                        │
│  modules/                 packages/                                    │
│  ├── ingestion/           ├── contracts/   (canonical schemas, events) │
│  ├── journey/             └── shared/      (db, auth, outbox, ids)     │
│  ├── risk/                                                           │
│  ├── cases/                                                          │
│  ├── tasks/                                                          │
│  ├── flights/                                                        │
│  ├── analytics/                                                      │
│  ├── integrations/        (source registry + health)                 │
│  ├── audit/                                                          │
│  └── api/                 (HTTP layer only — no domain logic)        │
│                                                                        │
│  apps/                                                                 │
│  ├── api/          (FastAPI ASGI app, REST + SSE)                    │
│  ├── consumer/     (broker consumer → normalisation → projections)   │
│  └── worker/       (risk evaluation, escalation sweeps, expiry)      │
└────────────────────────────────────────────────────────────────────────┘
```

Module rule: modules communicate **through domain services and events**,
never by importing each other's internals. `api/` maps HTTP to service
calls. `consumer/` and `worker/` reuse the same module services.

## 2. Components

| Component | Process | Responsibility |
|-----------|---------|----------------|
| Ingestion API | `api` | Authenticate sources, validate envelope, persist raw event, publish to broker. |
| Event consumer | `consumer` | Read raw events, normalise to canonical, deduplicate, persist, project journeys. |
| Journey engine | consumer/worker | Maintain ordered timeline, expected-vs-observed milestones, data quality. |
| Risk engine | `worker` | Evaluate rules per journey; emit `ConnectionAssessment`. |
| Case engine | `worker` + API | Open/update/close cases from assessments; enforce state machine. |
| Task engine | `worker` + API | Assignment, deadlines, ack tracking, escalation sweeps. |
| Flight context | consumer | Flight state, cut-offs, transfer aggregates. |
| Notifications | `worker` | Outbound notifications via configured channels (log adapter in MVP). |
| Audit | all | Append-only records for every state change. |
| Analytics | `api` + read models | Aggregations over cases, events, tasks. |

## 3. Data flow

```
Source systems / simulators
        │ POST /api/v1/integrations/events
        ▼
┌─ api ─────────────┐
│ Ingestion API      │  validate envelope → store raw → publish
└────────┬───────────┘
         ▼
   Event broker (Redpanda)          topics:
         │                          raw.events.v1
         ▼                          canonical.events.v1
┌─ consumer ──────────┐             dlq.events.v1
│ Normaliser           │             outbox.internal.v1
│ Dedup + quarantine   │
│ Canonical event store│
│ Journey projector    │
└────────┬────────────┘
         ▼
   PostgreSQL (canonical events, journeys, flights)
         │
         ▼
┌─ worker ────────────┐
│ Risk engine          │── assessments ──▶ case engine ──▶ tasks ──▶ notify
│ Escalation sweeper   │        │
└──────────────────────┘        ▼
                        Audit records (every transition)
         │
         ▼
   API read endpoints ──▶ Dashboard / SSE stream
```

## 4. Infrastructure

| Piece | Choice | MVP note |
|-------|--------|----------|
| API framework | FastAPI + Pydantic v2 | OpenAPI generated. |
| DB | PostgreSQL 16 | Single instance via Compose. |
| Broker | Redpanda (Kafka API) | Single node in Compose; `KafkaConsumer` abstraction so Kafka is swappable. |
| Cache/coordination | Redis | Rate limits, locks for sweeps, SSE fan-out pub/sub. |
| Raw payload store | S3-compatible (MinIO in dev) | `raw_events` row holds object key; payload bytes in object store. |
| Realtime | SSE (`/api/v1/stream`) | Simpler than WS for a dashboard; Redis pub/sub fans out across API replicas. |
| Migrations | Alembic | One linear chain per schema release. |
| Auth | JWT access + refresh, org-scoped claims | SSO is post-MVP. |

## 5. Cross-cutting mechanisms

### 5.1 Idempotency

- **Ingestion**: unique constraint on `(source_system_id, source_event_id)`.
  Replay/re-delivery returns `200` with the existing canonical event id.
- **Commands**: mutating endpoints accept `Idempotency-Key` header; stored
  in `idempotency_keys` table with request hash + response snapshot (24h TTL).
- **Consumers**: Kafka-style at-least-once delivery means consumer logic is
  idempotent by key, not by offset.

### 5.2 Outbox

DB writes that must produce downstream events (case created, task assigned)
insert into `outbox_events` **in the same transaction**. A relay in `worker`
publishes to `outbox.internal.v1` and marks `published_at`. No dual writes.

### 5.3 Ordering

- Canonical events carry `event_time` (when it happened) and `ingested_at`
  (when we learned). Projections sort by `event_time`, tie-break `ingested_at`.
- Consumers do **not** rely on broker ordering across sources; journey
  projection is order-tolerant (late/early events re-sorted, corrections
  appended — see 05).

### 5.4 Failure isolation

Each source is a separate consumer lane (partition key = `source_system_id`)
plus per-source rate limits. A poisoned source fills its own DLQ; other
sources keep flowing.

### 5.5 Time

A `Clock` abstraction injects time. Simulation and tests run on virtual
time; production on wall clock. All deadlines/cut-offs derive from it.

## 6. Architectural decision records (summary)

| ADR | Decision | Rationale |
|-----|----------|-----------|
| ADR-001 | Modular monolith, not microservices | Team size, deployment simplicity; broker gives async seams. |
| ADR-002 | Redpanda over Kafka for dev | Single binary, Kafka-compatible API. |
| ADR-003 | Append-only events; corrections, never rewrites | Auditability + replayability (spec §10.4). |
| ADR-004 | Outbox for state→event edge | Guarantees no lost downstream events. |
| ADR-005 | Rules engine before ML | Spec §8.1: explainable baseline; no labelled data yet. |
| ADR-006 | SSE over WebSockets for dashboard | One-way push suffices; simpler ops. |
| ADR-007 | UUIDv7 primary keys | Time-ordered, index-friendly, non-enumerable. |
| ADR-008 | Event time + ingestion time both stored | Delayed messages must not corrupt ordering or confidence. |
| ADR-009 | Raw payloads in object store | DB stays lean; restricted access enforced separately. |
| ADR-010 | Assessments immutable; re-evaluation appends | Preserves decision-time evidence for audit. |

## 7. Scaling posture

MVP: single API, single consumer, single worker replicas. Design
constraints that keep horizontal scaling available later:

- Consumer groups per lane; partition by source.
- Risk evaluation jobs dequeued from a work queue (not single-loop).
- Stateless API pods; SSE fan-out via Redis pub/sub.
- DB: indexes defined in 02; no cross-module joins that block sharding
  by station later.
