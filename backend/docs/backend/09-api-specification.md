# 09 — API Specification

REST, versioned `/api/v1`, JSON. OpenAPI generated from FastAPI schemas;
the generated spec is the contract of record. This doc defines cross-endpoint
conventions then enumerates resources.

## 1. Conventions

- **Auth:** `Authorization: Bearer <jwt>` except `/auth/*` and `/health`.
- **Envelopes:**
  - success → resource/JSON body directly
  - error → problem envelope:
    ```json
    {"error": {"code": "CASE_NOT_FOUND", "message": "...",
               "correlation_id": "req-...", "details": {}}}
    ```
- **Correlation:** `X-Request-ID` echoed; generated if absent; propagated
  to logs, audit and outbox events.
- **Idempotency:** mutating endpoints accept `Idempotency-Key` (UUID).
- **Pagination:** `?cursor=` + `?limit=` (default 50, max 200) →
  `{ "items": [...], "next_cursor": "..." }`. Cursor = opaque
  `(sort_key, id)` composite.
- **Filtering:** query params per endpoint; unknown params → 400.
- **Timestamps:** ISO-8601 UTC.
- **Status codes:** 200 ok / 201 created / 202 accepted-async / 204 /
  400 validation / 401 / 403 scope / 404 / 409 state or idempotency
  conflict / 422 schema / 429 rate / 5xx.

## 2. Auth

| Method & path | Purpose |
|---|---|
| `POST /auth/login` | email+password → access (15m) + refresh (12h) tokens |
| `POST /auth/refresh` | rotate refresh token |
| `GET /auth/me` | profile + roles + scopes |

JWT claims: `sub` (user id), `org`, `roles[]` each
`{role, station_id?, area?}`.

## 3. Ingestion (source-facing)

| Endpoint | Notes |
|---|---|
| `POST /integrations/events` | single or batch; per-item results (04 §2) |
| `POST /integrations/import` | multipart CSV/JSON batch import |
| `GET /integrations/sources` | registered sources + health rollup |
| `GET /integrations/sources/{id}/health` | lag, rates, status |
| `GET /integrations/quarantine` | paged, filter by reason/source |
| `POST /integrations/quarantine/{id}/reprocess` | Admin only |
| `POST /events/manual` | manual operational update → same pipeline |

## 4. Flights

| Endpoint | Returns |
|---|---|
| `GET /flights` | filter: station, status, window, has_risk |
| `GET /flights/{id}` | detail incl. `baggage_cutoff_at` |
| `GET /flights/{id}/transfer-summary` | expected bags, confirmed, awaiting, at-risk, open cases, source freshness |
| `GET /flights/{id}/recovery-cases` | grouped case list |

## 5. Bags & journeys

| Endpoint | Returns |
|---|---|
| `GET /bags/{id}` | bag header (tag masked per permission) |
| `GET /bags/{id}/journey` | projection in 05 §8 |
| `GET /bags/{id}/events` | paged canonical timeline |
| `GET /bag-journeys/{id}/risk` | latest assessment + factor list |
| `GET /bag-journeys/{id}/assessments` | assessment history |

## 6. Recovery cases

| Endpoint | Notes |
|---|---|
| `GET /recovery-cases` | queue. Filters: `station, flight_id, risk_level, status, team, assigned_to_me, overdue`. Sorts: `priority`, `deadline`, `age` |
| `POST /recovery-cases` | manual open (Controller+); body: `bag_journey_id`, `reason` |
| `GET /recovery-cases/{id}` | summary, factors, milestones, recommendations, tasks, comments, audit-lite timeline |
| `POST /recovery-cases/{id}/acknowledge` | |
| `POST /recovery-cases/{id}/assign` | `{team_id?, user_id?, reason}` |
| `POST /recovery-cases/{id}/escalate` | `{reason}` |
| `POST /recovery-cases/{id}/resolve` | `{resolution_code, note}` → `AWAITING_VERIFICATION` unless code is `FALSE_ALARM`/`CANCELLED` |
| `POST /recovery-cases/{id}/verify` | system use / admin override: `{event_id}` must be authoritative |
| `POST /recovery-cases/{id}/comments` | append comment |
| `GET /recovery-cases/{id}/events` | case_event timeline |

## 7. Tasks

| Endpoint | Notes |
|---|---|
| `GET /tasks` | filters: mine, team, case, status, overdue |
| `POST /tasks` | ad-hoc task on a case (Controller+) |
| `POST /tasks/{id}/accept` | → ACKNOWLEDGED |
| `POST /tasks/{id}/complete` | `{note, evidence_event_id?}` |

## 8. Analytics

| Endpoint | Metrics |
|---|---|
| `GET /analytics/transfer-performance` | volumes, success/missed rates by period |
| `GET /analytics/recovery-performance` | detection→ack, resolution times, recovery rate |
| `GET /analytics/event-quality` | completeness, duplicate rate, lag by source |
| `GET /analytics/risk-performance` | alert precision/recall vs outcomes |

Params: `from`, `to`, `station_id`, `flight_id`, `group_by`. Definitions in 12.

## 9. Admin

| Endpoint | Notes |
|---|---|
| `GET/PUT /admin/stations/{id}/config` | cut-offs, windows, thresholds, playbooks |
| `POST /admin/journeys/rebuild` | projection rebuild |
| `GET /admin/audit` | audit search (admin; scope-limited roles get own-scope view) |
| `GET/POST /admin/sources`, `…/users`, `…/teams` | config CRUD |

## 10. Realtime

`GET /stream` — SSE, org+scope-filtered. Event kinds:
`case.opened`, `case.updated`, `case.escalated`, `task.*`,
`flight.updated`, `source.health`, `assessment.new`.

Payload = minimal ref object; clients fetch detail. Fan-out via Redis
pub/sub from outbox relay. Reconnect with `Last-Event-ID` resumes from
stream log (15m retention).

## 11. Rate limits & abuse

- Source endpoints: per-source bucket (04 §4).
- User endpoints: 300 req/min/user default; 429 + `Retry-After`.
- `POST /recovery-cases` and manual events: stricter (30/min) + audit.
