# 19 — Adapter Interface Contract

Phase 6 output: the contract every event-source adapter must satisfy to feed
BagFlow. An adapter is **transport + mapping** — it acquires source data by
whatever mechanism the source offers and emits canonical envelopes (doc 03)
into the ingestion pipeline (doc 04). The pipeline itself never changes to
accommodate a source; all source-specific knowledge lives at the adapter
edge.

Audience: whoever builds the production adapters post-MVP (Type B baggage
messaging, vendor APIs, handler systems) and whoever evaluates whether a
real source can meet the contract during ops interviews.

## 1. What the adapter must deliver

Every event, regardless of source, arrives as the canonical envelope of
doc 03 §1. The adapter's job is to produce these guarantees:

| # | Requirement | Why it matters |
|---|-------------|----------------|
| A1 | `source.system` identifies a **registered** `SourceSystem` matching the bearer credential | intake rejects mismatches (`UNREGISTERED_SOURCE`) |
| A2 | `source.event_id` is **unique within the source and stable across retransmission** | it is the dedup key `(source, event_id)`; unstable ids defeat dedup, non-unique ids lose events |
| A3 | `event_time` is UTC, timezone-aware, ≤ 60s in the future | drives journey ordering; sources sending local times must resolve them at the adapter |
| A4 | `station` is the IATA code where the physical event occurred, and is registered | `UNKNOWN_STATION` quarantine |
| A5 | `flight_reference` describes the correct **leg** (see §3) | wrong leg → wrong journey linkage → silently wrong projections |
| A6 | `event_type` is a canonical enum member (03 §2) | `UNKNOWN_EVENT_TYPE` quarantine |
| A7 | Required scope references present: bag-scoped types need `bag_reference`; flight-scoped need `flight_reference` | `INVALID_SCHEMA` quarantine |
| A8 | `confidence` honestly reflects evidence quality (`SOURCE_CONFIRMED` for direct observations only) | feeds risk data-confidence; lying degrades the product silently |

## 2. What the pipeline guarantees back

- **Order tolerance:** any arrival order, any lateness. `event_time` (not
  arrival order) positions the event in the journey; projections re-fold.
- **At-least-once safety:** redelivery dedups on the A2 key; a duplicate
  storm is a lookup cost, never a correctness problem.
- **Per-item independence:** a bad item never fails its batch — it
  quarantines with a reason code and appears on the health surface.
- **Replay tolerance:** events carrying `attributes.replay = true` are
  exempt from delayed-delivery quality flags (catch-up is expected lag).
- **Corrections:** a later event with `attributes.supersedes = "<source_
  event_id>"` replaces its predecessor in projections; both are retained
  for audit. Only the same source may supersede its own event.

## 3. Flight-reference leg semantics (the subtle rule)

`flight_reference` is **not** "the flight this message mentions" — it is
determined by event class:

| Class | Types | `flight_reference` = |
|-------|-------|----------------------|
| Inbound | `BAG_ACCEPTED`, `BAG_LOADED`, `BAG_UNLOADED` | the flight **carrying** the bag into the transfer station |
| Outbound | all other bag-scoped types | the **onward** flight the bag is aiming for |
| Flight | `FLIGHT_*` types | the flight being updated |

Rationale: `BAG_UNLOADED` reports the bag coming **off** an aircraft — the
aircraft it came off is the inbound leg. An adapter mapping a scan at the
transfer belt that happens to display the onward flight on the screen must
still emit `BAG_UNLOADED` with the **inbound** flight_reference. (This is
the exact bug class the synthetic generator had in Phase 1.)

Source vocabularies that conflate legs (e.g. a message listing both
flights) must pick per this table — the normaliser resolves flights via
`(flight_number, leg)` within ±36h of `event_time`.

## 4. Transport options

| Transport | Endpoint | Status | Use |
|-----------|----------|--------|-----|
| REST push | `POST /api/v1/integrations/events` | implemented | sources that can POST envelopes (or adapters that bridge for them) |
| File import | `POST /api/v1/integrations/import` | implemented | CSV/JSON catch-up files; rows get `replay: true` + content-hash ids when unkeyed |
| Internal emitters | broker `raw.events.v1` | implemented | simulators, mock providers |
| Type B listener | — | **candidate** | IATA baggage messaging feeds (§5) |
| Vendor poll/subscribe | — | **candidate** | per-vendor SaaS APIs (§5) |

All transports converge on the same intake validator → raw persistence →
normaliser path. Nothing downstream distinguishes them except
`source_system`.

### 4.1 File import format

Multipart `file` field; `.json` (object / array / `{"events": [...]}`) or
`.csv` (header row). CSV columns = envelope field names; `source_event_id`
maps to `source.event_id`; `attr_<name>` columns map into `attributes`.
Missing `source_event_id` → deterministic `import-<sha256(row)>` so a
re-import dedups. `source.system` is stamped from the credential — file
contents cannot impersonate another source. Cap: `import_max_rows`
(default 5000).

## 5. Candidate production adapters

### 5.1 IATA Type B baggage messaging (primary target)

The industry's legacy baggage feed (IATA Res 745 / RP 1745 family):
teletype-style messages — BSM (source/check-in), BTM (transfer), BPM
(processed/scan), BUM (unload) — carried over dedicated links or vendor
gateways. Mapping sketch, **to be validated against the deployed dialect**
during discovery:

| Operational meaning | Canonical event |
|---------------------|-----------------|
| check-in / bag created | `BAG_ACCEPTED` |
| bag dispatched onto outbound | `BAG_LOADED` |
| arrival / unload scan | `BAG_UNLOADED` |
| transfer in/out scans | `BAG_TRANSFER_DELIVERED` / `BAG_TRANSFER_RECEIVED` |
| sortation scan | `BAG_SORTED` |
| dispatched to loading point | `BAG_SENT_TO_LOADING` |
| load-reconciled onto outbound | `BAG_LOADING_CONFIRMED` |
| source asserts offload/miss | `BAG_CONNECTION_MISSED` |

Type-B-specific contract work for the real adapter:

- **Event-id synthesis:** messages carry no unique id — the adapter must
  derive `source.event_id` deterministically (hash of message fields +
  sequence) so retransmission dedups (A2).
- **Local times:** message timestamps are often local to the emitting
  station — resolve against the station's timezone → UTC (A3).
- **Retransmission storms:** Type B resends aggressively on ack failure;
  harmless given dedup, but volume sizing should assume 2–5× logical
  event count.
- **Corrections:** repeated messages with updated fields → `supersedes`.
- **Partial coverage:** not every station emits every scan point; gaps
  must not be papered over — missing milestones are exactly what the
  risk engine watches for.

### 5.2 Vendor / airport APIs

Per-vendor adapters translating proprietary event vocabularies. The
contract is identical; the adapter additionally owns auth refresh, polling
cursors, and vocabulary drift (vendor schema changes land as adapter
releases, never pipeline changes).

### 5.3 Handler / task systems

`HANDLING_TASK_*` events mirror external work states into BagFlow tasks.
Same rules; the correlation key is the task's external id in
`attributes.external_ref`.

## 6. Source onboarding runbook

1. Create `Organisation` + `SourceSystem` (name, `source_type`, org link).
2. Issue a bearer credential (token shown once; only the hash persists).
3. Register every `Station` the source will report for.
4. Verify: send one event → `ACCEPTED`; resend → `DUPLICATE`; wrong
   station → `UNKNOWN_STATION` quarantine.
5. Monitor `GET /integrations/sources/{id}/health` — lag/quarantine
   rates drive `HEALTHY/DEGRADED/STALE/DOWN`, which the risk engine
   consumes as data-confidence.
6. Tune `rate_limit_source_events_per_second` / burst for the source's
   real volume (default 100/s + 500 burst counts *items*, not requests).

## 7. Stage-2 (model) data requirements

Adapters should preserve information the rules engine doesn't yet consume
but a learned model will want — via `attributes`, never new envelope
fields (schema stays stable):

- equipment/handler identifiers (`attr_handler`, `attr_device`, `attr_lane`)
- aircraft / stand / gate identifiers
- raw source codes alongside mapped types (`attr_source_code`)
- derived metrics the source computes (dwell times, weights)

Everything ingested is already preserved byte-for-byte in the payload
store, so nothing is irreversibly lost — but attributes make features
cheap.

## 8. Ops-interview checklist (feeds Phase 6 validation)

Questions for each real source candidate:

1. What transport does it actually offer? (push, file drop, Type B, none?)
2. Does it have a stable per-event id, or must we synthesize one?
3. Which scan points does it emit — and which does it *reliably* emit?
4. Are timestamps UTC or station-local? Clock discipline?
5. Does it distinguish legs (§3), or just echo the screen's flight?
6. Retransmission/correction behaviour under link failure?
7. Coverage: what fraction of transfer bags get a `BAG_LOADING_CONFIRMED`
   equivalent today? (Determines realistic verification rates.)
8. Who owns the source and how do we get a test credential + replayable
   sample feed?
