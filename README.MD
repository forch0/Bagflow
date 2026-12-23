# BagFlow

**Real-time transfer-bag recovery for airline operations.**

Airlines lose bags at connections. A bag offloads flight A, must cross the
airport, and load onto flight B — often in under an hour. Today, ops teams
find out a bag missed its connection *after* the plane pushes back, and
recovery runs on phone calls and spreadsheets.

BagFlow watches every bag's journey in real time, predicts which transfers
will fail **before** departure, opens a recovery case automatically, and
drives a human operator through the fix — while there is still time to
fix it.

Think of it as an air-traffic-control tower for bags: the moment the system
sees `BAG_UNLOADED` at Terminal 5 and knows the connection leaves in 50
minutes, it computes the deadline, scores the risk, and ranks the bag on a
controller's screen by urgency — with recommended next steps. Every scan,
intervention, and decision is recorded for audit.

## What it does

| | |
|---|---|
| **Event spine** | Any source format (BHS, carrier feeds, vendor APIs, manual entry, CSV/JSON import) normalises into canonical events. Out-of-order delivery converges to the same state; replay rebuilds projections deterministically. |
| **Journey truth** | Per-bag milestone timeline — expected / confirmed / overdue — with confidence levels and superseded-event handling. |
| **Risk engine** | Rules-based scoring (RULES_V1): transparent factors, explainable scores, recommended next steps. Interface designed so a learned model can swap in later. |
| **Recovery workflow** | Cases auto-open and dedup, ranked by time-to-cutoff. Acknowledge / assign / escalate / verify with tasks, comments, and idempotent writes. |
| **Analytics** | Transfer performance, recovery performance, event quality, risk precision/recall, handoff latency — every response carries `data_coverage` so stale sources are honest. |
| **Live ops** | Server-sent events stream case opens, verifications, and journey changes to the console. |
| **Security** | Capability + station-scoped RBAC on every endpoint (SSE payloads included), rotating refresh tokens with family revocation on reuse, append-only audit, bag-tag masking for non-operational roles, forged-claim rejection. |
| **Honest ops** | Quarantine + reprocess for malformed events, per-item independence (one bad row never blocks a batch), idempotency keys, rate limiting, Prometheus `/metrics`. |

## A use case, end to end

Bag `0038123456` lands at JFK T7 on BA184, connecting to DL482 out of T4 —
83 minutes on the clock:

| Time | What the system does |
|---|---|
| `T-83m` | BHS publishes `BAG_UNLOADED`; ingest dedups it, the projector marks the inbound leg complete and expects a `TRANSFER_DELIVERED` scan next |
| `T-50m` | No transfer scan. The risk engine raises the score — factors: *missing milestone*, *time-to-cutoff*, *station congestion* — and recommends "dispatch runner to T7 belt 4" |
| `T-49m` | A recovery case auto-opens, deduped and ranked in the queue by time-to-cutoff; SSE pushes it to every scoped controller's screen |
| `T-45m` | Controller acknowledges the case (SLA timer recorded), assigns the dispatch task to a ramp agent |
| `T-28m` | Agent scans the bag rush-loaded onto the transfer cart — milestones catch up, the risk score collapses |
| `T-6m` | `BAG_LOADED` on the outbound leg → journey verified, case auto-closes as **RECOVERED** |
| after | Analytics books it as *recovered-with-intervention*; the audit trail holds every event, action, and actor for the dispute that never comes |

Without BagFlow that bag is a spreadsheet row discovered at T+2 hours —
and a passenger at the wrong carousel.

## Stack

**FastAPI · SQLAlchemy 2 (async) · PostgreSQL · Kafka (Redpanda) · Redis · Alembic · SSE · Prometheus**

The production topology runs three processes — API, consumer, worker — on
Postgres + Kafka. A zero-infra fallback mode (SQLite + in-memory broker)
exists for tests and quick demos; the same code paths run on both.

## Architecture

```
sources (BHS / carriers / vendors / manual / file import)
   │  POST /integrations/events  ·  POST /integrations/import
   ▼
raw event ingest ── quarantine (per-item validation, dedup, rate limits)
   │
   ▼  Kafka: raw.events.v1
consumer ── normaliser ──► canonical events (order-tolerant, at-least-once safe)
   │
   ▼
journey projector ── milestone timeline, supersede/correction   (PostgreSQL)
   │
   ▼
risk engine ── score + factors + recommended next steps
   │
   ▼
recovery cases ── dedup, SLA, tasks, escalation, verification
   │                                                outbox ──► worker relay
   ├─► analytics endpoints          ┌─ ops console (frontend/)     │
   └─► GET /events/stream (SSE) ────┘  (Next.js + TypeScript) ◄────┘
```

- **Event-sourced reads** — projections rebuild by re-folding canonical
  events through the same projector (`POST /admin/journeys/rebuild`).
- **Outbox pattern** — domain events publish through a relayed outbox, so
  SSE/notifications never race the write transaction.
- **At-least-once + idempotent consumers** — dedup at ingest and at case
  creation makes redelivery safe end to end.

## Layout

- `backend/` — FastAPI service (see `backend/README.md` for full run docs)
- `frontend/` — ops console UI (Next.js + TypeScript, in progress)

## Quickstart

```bash
cd backend
docker compose up -d postgres redpanda redis
cp .env.example .env                      # DATABASE_URL / BROKER_* already set for the compose services
pip install -e ".[dev]"
alembic upgrade head
python -m bagflow.simulation.seed         # demo scenario data
make run-api        # API        → http://localhost:8000/docs
make run-consumer   # canonical event pipeline   (separate shell)
make run-worker     # outbox relay               (separate shell)
```

Zero-infra demo instead: point `DATABASE_URL` at SQLite and
`BROKER_BACKEND=memory` in `.env` — the consumer then embeds in the API
process. Full details in `backend/README.md`.

## Docs

`backend/docs/backend/` — the 19-document spec the system is built against
(domain model, canonical events, API spec, RBAC, security, observability,
adapter interface, roadmap). `backend/docs/decisions/` — ADRs.
`backend/docs/benchmarks/` — recorded load numbers.

## Status

Backend: complete spec surface, 91 tests green (unit / integration /
security / resilience), verified live on Postgres + Kafka.
Frontend: scaffolded next. Real adapters: blocked on source-system access.
