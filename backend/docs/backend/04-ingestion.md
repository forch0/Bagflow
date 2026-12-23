# 04 — Ingestion Pipeline

Purpose: accept operational events from authorised sources, preserve raw
payloads, validate, deduplicate, and deliver to normalisation — without
assuming order or exactly-once delivery.

## 1. Entry points (MVP)

| Adapter | Mechanism | Use |
|---------|-----------|-----|
| REST webhook | `POST /api/v1/integrations/events` | Push from source systems/simulators |
| CSV/JSON import | `POST /api/v1/integrations/import` | Batch upload of event files |
| Synthetic generator | internal emitter to broker | Demo scenario (see 13) |
| Mock flight provider | internal emitter | Schedules/delays |
| Mock handler provider | internal emitter | Task events |

Production candidates (Type B baggage messaging, vendor APIs) are post-MVP;
the adapter interface is designed so each is a new mapping + transport, not
a pipeline change.

## 2. Ingestion request

```http
POST /api/v1/integrations/events
Authorization: Bearer <source-token>
Content-Type: application/json
```

Body: single event or `{ "events": [...] }` batch (max 500).

Response:

```json
{
  "accepted": 12,
  "rejected": 1,
  "duplicates": 2,
  "results": [
    {"source_event_id": "e-1", "status": "ACCEPTED", "event_id": "evt_..."},
    {"source_event_id": "e-2", "status": "DUPLICATE"},
    {"source_event_id": "e-3", "status": "QUARANTINED", "reason": "UNKNOWN_STATION"}
  ]
}
```

Batch items are independent — a bad item never fails the batch.

## 3. Pipeline stages

```
HTTP intake ─▶ auth + rate limit ─▶ envelope validation
      ─▶ raw_event insert (payload → object store)
      ─▶ publish raw.events.v1 ─▶ 202 response
                                        │
consumer: normalise ─▶ validate ─▶ dedup ─▶ canonical persist
      ─▶ journey projection ─▶ canonical.events.v1
```

1. **Envelope validation (sync, cheap):** JSON shape, required envelope
   fields, station code exists, source registered & active. Hard failures
   → `QUARANTINED` immediately.
2. **Raw persistence:** payload bytes → object store; `raw_event` row → DB.
   This happens **before** deeper validation so bad data is never lost.
3. **Broker publish:** partition key `source_system_id` (source isolation).
4. **Normalisation (async):** map to canonical schema, resolve references
   (`bag_reference` → `bag_id`, `flight_reference` + date → `flight_id`),
   run full validation (03 §5), persist `canonical_event`.
5. **Dedup:** unique `(source_system_id, source_event_id)`; conflict →
   acknowledge as duplicate, no downstream effects.
6. **Projection handoff:** consumer feeds journey engine in-process.

## 4. Source authentication & identity

- Each `SourceSystem` has API credentials (MVP: static bearer tokens,
  hashed at rest). Token claim carries `source_system_id`; the body
  cannot override it.
- Per-source rate limit (Redis token bucket; default 100 events/s, burst 500).
- `MANUAL` source type = authenticated UI users submitting operational
  updates through `POST /api/v1/events/manual` (goes through identical
  pipeline, flagged `SOURCE_CONFIRMED` only for permitted roles).

## 5. Quarantine

`raw_event.validation_status = QUARANTINED` + reason code:

| Reason | Trigger |
|--------|---------|
| `INVALID_SCHEMA` | fails canonical validation |
| `UNKNOWN_STATION` | station not registered |
| `UNKNOWN_EVENT_TYPE` | unmapped/unsupported type |
| `FUTURE_EVENT_TIME` | beyond skew leeway |
| `UNREGISTERED_SOURCE` | token ok, source suspended |
| `MALFORMED_PAYLOAD` | not parseable JSON |

Quarantined events appear on the integration-health screen
(`GET /api/v1/integrations/quarantine`) and can be **reprocessed** after a
mapping fix via `POST /api/v1/integrations/quarantine/{id}/reprocess`
(Admin only). Reprocessing re-runs the pipeline with the original
`received_at`.

## 6. Ordering & lateness

- Consumers tolerate any arrival order. `event_time` (not arrival) drives
  journey position; projection re-sorts on insert.
- A "late" event is `event_time < journey's latest event_time`.
  Late events: (a) re-sort timeline, (b) may reduce risk/confidence,
  (c) trigger assessment re-evaluation, (d) flagged `quality_flags +=
  LATE_ARRIVAL` for analytics.
- Delayed *delivery* (big `ingested_at − event_time` gap) is tracked per
  source as a health metric.

## 7. Health tracking per source

Derived continuously (also queryable at `.../sources/{id}/health`):

- `last_event_at`, `last_error_at`
- events/min (rolling 5m), quarantine rate, duplicate rate
- median `ingested_at − event_time` lag
- `health_status`: `HEALTHY` | `DEGRADED` (lag/quarantine over threshold)
  | `STALE` (no events for N minutes when active expected) | `DOWN`

`STALE/DOWN` feeds data-confidence in the risk engine — a silent source
lowers confidence, it never auto-resolves cases.

## 8. Failure handling

| Failure | Behaviour |
|---------|-----------|
| Validation poison event | DLQ topic `dlq.events.v1` + quarantine row; consumer continues. |
| DB write failure | consumer retries with backoff; poison after 8 tries → DLQ. |
| Object store unavailable | ingestion returns 503 (raw payload can't be preserved — don't accept silently). |
| Broker down | API buffers to `outbox`-style staging table; health = `DOWN`. |
| Duplicate storm | dedup is DB-constraint enforced, so storms are safe (cost = lookups). |

## 9. Config knobs

`integrations.ingestion`: `batch_max`, `rate_limit_per_source`,
`skew_leeway_seconds`, `stale_after_minutes`, `lag_warn_seconds`,
`quarantine_reprocess_role`.
