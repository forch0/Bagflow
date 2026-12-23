# 18 — Backend Implementation Roadmap

Maps product phases (spec §20) to backend deliverables. Each phase ends
green on its acceptance gate before the next begins.

## Phase 1 — Domain foundation (spec: event-driven journey backend)

Build order:

1. `packages/contracts` — canonical event Pydantic schemas (03).
2. DB schema + Alembic migrations (02): orgs, stations, users/roles,
   flights, bags, journeys, events, source systems.
3. Ingestion API + raw store + broker publish (04).
4. Consumer: normalise → dedup → canonical persist → project (04, 05).
5. Journey engine milestones + data quality (05).
6. Idempotency + outbox + audit plumbing (01 §5, 11).
7. Synthetic generator + seed data (13 §5).

**Gate:** ingest scripted events → correct journeys, dedup & reorder
correct, audit complete. `make test-integration` green.

## Phase 2 — Connection intelligence (spec: explainable risk)

1. Flight context + station config + cut-off computation.
2. RULES_V1 evaluator + factor generation (06).
3. Re-evaluation triggers (event, flight update, time tick).
4. `GET .../risk` + `.../assessments` endpoints.
5. Hysteresis + confidence model.

**Gate:** seeded scenario produces expected categories with correct
reason lists; confidence degrades when a source stalls.

## Phase 3 — Recovery operations (spec: complete workflow)

1. Case engine + state machine + playbook task seeding (07, 08).
2. Case/task APIs + queue endpoint + RBAC (09, 10).
3. Ack/escalation sweeper + notifications (LOG + SSE).
4. Outcome verification against evidence (11 §4).
5. SSE stream + outbox relay for realtime.

**Gate:** demo scenario drives full open→verify loop; unassignable or
evidence-less recovery paths correctly blocked.

## Phase 4 — Operations surface support

Backend work supporting the frontend phase:

1. Flight transfer-summary aggregates.
2. Queue filtering/sorting/pagination per 09.
3. Journey timeline read model.
4. Analytics endpoints v1 (12).
5. Integration-health + quarantine APIs.
6. Manual-event endpoint.

**Gate:** every dashboard screen has a working, scoped API; OpenAPI
published; frontend can build without mocks.

## Phase 5 — Hardening

1. Chaos/resilience suite wired into CI (16 §3).
2. Larger synthetic datasets + load benchmark.
3. Replay tooling + rebuild endpoint.
4. Analytics rollups if query cost demands.
5. Security test pass + denylist verification.
6. Decision records in `docs/decisions/`.

**Gate:** resilience suite green; benchmark numbers recorded; no
critical findings open.

## Phase 6 — Validation & integration discovery (non-code)

Real-world integration options, ops interviews — informs adapter v2 and
the Stage-2 model data requirements. Backend output: documented adapter
interface contract.

## Dependency summary

```
contracts ─▶ ingestion ─▶ normalise/project ─▶ risk ─▶ cases ─▶ tasks
     │            │              │               │        │        │
  audit/outbox/RBAC/simulation cut across all phases from Phase 1
```
