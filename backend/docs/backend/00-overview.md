# 00 — Backend Overview

> BagFlow backend specification — index and reading guide.
> Derived from `docs/fullproduct.md` (Product specification v1.0).

## Purpose

This directory contains the backend engineering specification for BagFlow, the
baggage connection recovery platform. Each document specifies one subsystem at a
level of detail sufficient to implement it without further design decisions.

The backend is a **modular, event-driven monolith** (Python + FastAPI) with
separately deployable event consumers and workers. It exists to answer one
operational question: *which transfer bags are at risk of missing their onward
flight, and what is being done about it?*

## Document index

| Doc | Title | Contents |
|-----|-------|----------|
| 00 | Overview | This file. Scope, index, glossary. |
| 01 | Architecture | Components, data flow, deployment topology, ADRs. |
| 02 | Domain model | Entities, fields, relationships, invariants, DB schema. |
| 03 | Canonical events | Event envelope, event types, versioning, confidence. |
| 04 | Ingestion | Adapters, ingestion API, validation, dedup, quarantine. |
| 05 | Journey engine | Bag journey reconstruction, expected vs observed events. |
| 06 | Risk engine | Rules-based scoring, reason codes, confidence, triggers. |
| 07 | Recovery cases | Case lifecycle, state machine, priority, verification. |
| 08 | Tasks & escalation | Task model, assignment, deadlines, escalation, notify. |
| 09 | API specification | REST endpoints, envelopes, errors, pagination, realtime. |
| 10 | Auth & RBAC | Roles, permission scopes, enforcement model. |
| 11 | Audit & evidence | Audit record model, append-only guarantees, retention. |
| 12 | Analytics | Metric definitions, aggregation model, endpoints. |
| 13 | Simulation | Synthetic generators, demo scenario, seed data. |
| 14 | Security & privacy | Threat model, controls, data minimisation. |
| 15 | Observability | Logging, metrics, tracing, health endpoints. |
| 16 | Testing | Test strategy, fixtures, resilience scenarios. |
| 17 | Deployment | Environments, Docker Compose, migrations, config. |
| 18 | Roadmap | Implementation phases mapped to product roadmap. |

## Backend scope

In scope (per product spec §4.1 and §16):

- Event ingestion with idempotent, out-of-order tolerant processing.
- Canonical event normalisation and a restricted raw-event store.
- Per-bag journey reconstruction (an event-derived view, not live tracking).
- Rules-based connection-risk assessment with explainable reasons.
- Recovery case lifecycle: create → prioritise → assign → work → verify.
- Task assignment, acknowledgement deadlines and escalation.
- Flight-centred transfer summaries and the recovery queue.
- Operational analytics and integration/data-health reporting.
- RBAC-scoped REST API, audit trail, and synthetic simulation tooling.

Out of scope (per product spec §4.2 and §16 "Explicitly out of MVP"):

- Any control of physical baggage equipment or safety-critical systems.
- Authoritative replacement for BRS/BHS/DCS/flight-ops systems.
- Live airport/airline integrations (MVP uses synthetic adapters only).
- Trained ML risk models (rules baseline only until labelled data exists).
- Passenger-facing features and automated itinerary/compensation changes.

## Conventions used across these docs

- **Identifiers**: UUIDv7 for all internal primary keys (time-ordered).
- **Timestamps**: UTC `TIMESTAMPTZ` in storage; ISO-8601 `Z` on the wire;
  station-local rendering is a frontend concern.
- **Enums**: `UPPER_SNAKE_CASE` strings, stored as DB enums or CHECKed text.
- **Money/dates**: none (no billing in MVP).
- **Errors**: RFC-9457-style problem envelope, see `09-api-specification.md`.
- **Versioning**: `/api/v1/` path prefix; event schemas carry `schema_version`.
- **Naming**: `snake_case` fields, `kebab-case` paths, `PascalCase` entities.

## Glossary

| Term | Meaning |
|------|---------|
| Bag journey | The reconstructed event history of one bag across one connection. |
| Canonical event | Source-agnostic normalised event in the BagFlow schema. |
| Connection | Inbound flight → station transfer → outbound flight for one bag. |
| Cut-off | Operational deadline after which loading is no longer accepted. |
| MCT | Minimum connection time for the station/route. |
| Recovery case | Owned unit of work opened when risk thresholds are met. |
| Recovery task | A concrete, assignable action within a case. |
| Assessment | One point-in-time risk evaluation of a bag journey. |
| Source system | An upstream system that emits operational events. |
| Confidence | Quality of evidence (`SOURCE_CONFIRMED`, `INFERRED`, `UNKNOWN`). |
| Quarantine | Holding area for events failing validation. |
| Outbox | DB table guaranteeing atomic state-change + event publication. |

## Non-negotiable product invariants

These must hold everywhere in the backend (from product spec §3, §6, §14):

1. A missing scan is never treated as proof of a physically missing bag.
2. A case is never marked `RECOVERED` on user click alone — an authoritative
   source event (e.g. `BAG_LOADING_CONFIRMED`) or an explicitly permitted
   fallback path is required.
3. Risk scores are labelled as scores; calibrated probabilities are only
   exposed when a real model exists (`estimated_miss_probability` stays NULL).
4. Every state change produces an audit record.
5. Duplicate source events never produce duplicate effects.
6. Stale data is displayed as stale — freshness is first-class metadata.
