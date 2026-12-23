# 03 — Canonical Event Model

The canonical event is BagFlow's internal, source-agnostic representation.
Adapters map each source vocabulary into this model (spec §12). Schemas are
defined once in `packages/contracts` as Pydantic models and versioned.

## 1. Envelope

```json
{
  "event_id": "evt_01J_SYNTHETIC",
  "event_type": "BAG_TRANSFER_DELIVERED",
  "schema_version": "1.0",
  "bag_reference": "BAG-SYN-000184",
  "journey_reference": "JR-8842",
  "flight_reference": "BA081",
  "station": "LHR",
  "event_time": "2026-12-22T18:41:00Z",
  "ingested_at": "2026-12-22T18:41:04Z",
  "source": {
    "system": "synthetic_brs",
    "event_id": "source-event-184"
  },
  "location_reference": "TRANSFER_AREA_A",
  "confidence": "SOURCE_CONFIRMED",
  "attributes": {},
  "correlation_id": "req-9f31..."
}
```

| Field | Required | Rules |
|-------|----------|-------|
| event_id | yes | source-assigned id; dedup key part |
| event_type | yes | enum below |
| schema_version | yes | semver of contracts package |
| bag_reference | conditional | required for bag-scoped types |
| flight_reference | conditional | required for flight-scoped types |
| station | yes | IATA code; must be a known `Station` |
| event_time | yes | not in the future (leeway: +60s clock skew) |
| ingested_at | set by us | server receipt time, never trusted from source |
| source.system | yes | must match a registered `SourceSystem` |
| source.event_id | yes | unique within source |
| location_reference | no | opaque token, e.g. `TRANSFER_AREA_A` |
| confidence | yes | `SOURCE_CONFIRMED` \| `INFERRED` \| `UNKNOWN` |
| attributes | no | per-type extension bag |

## 2. Event types

### Bag-scoped (require `bag_reference`)

| Type | Meaning | Authoritative for |
|------|---------|-------------------|
| `BAG_ACCEPTED` | Bag accepted at origin check-in | journey start |
| `BAG_LOADED` | Loaded on inbound flight | inbound carriage |
| `BAG_UNLOADED` | Unloaded from inbound aircraft | arrival-side milestone |
| `BAG_TRANSFER_DELIVERED` | Delivered to transfer area | transfer custody handoff |
| `BAG_TRANSFER_RECEIVED` | Received/scanned in transfer area | transfer presence |
| `BAG_SORTED` | Sorted toward outbound flight | onward routing |
| `BAG_SENT_TO_LOADING` | Dispatched to outbound loading point | final leg started |
| `BAG_LOADING_CONFIRMED` | Loaded/reconciled on outbound flight | **recovery verification** |
| `BAG_CONNECTION_MISSED` | Source asserts missed connection | outcome |
| `BAG_RECOVERY_CONFIRMED` | Source asserts alternative recovery | outcome |

### Flight-scoped (require `flight_reference`)

| Type | Meaning |
|------|---------|
| `FLIGHT_DELAY_UPDATED` | New ETD/ETA |
| `FLIGHT_GATE_CHANGED` | Gate/stand change |
| `FLIGHT_STATUS_CHANGED` | Boarding/departed/cancelled/diverted |
| `FLIGHT_CUTOFF_UPDATED` | Operational cut-off changed |

### Task/operational (from handler systems)

| Type | Meaning |
|------|---------|
| `HANDLING_TASK_CREATED` | External task opened |
| `HANDLING_TASK_ACKNOWLEDGED` | External task accepted |
| `HANDLING_TASK_COMPLETED` | External task done, with evidence ref |

New types are additive-only within a schema major version.

## 3. Confidence semantics

| Level | Meaning | UI treatment |
|-------|---------|--------------|
| `SOURCE_CONFIRMED` | Direct event from an authoritative source | shown as fact |
| `INFERRED` | Derived by normaliser/rules (e.g. implied delivery) | shown as estimate |
| `UNKNOWN` | Contradictory or unverifiable data | shown as gap |

`UNKNOWN` is used when two non-superseding events contradict (e.g. bag both
`BAG_SORTED` and never `BAG_TRANSFER_RECEIVED`) — the contradiction itself
is evidence the risk engine consumes.

## 4. Corrections & superseding

Sources may emit corrections: a new event with
`attributes.supersedes = "<source_event_id>"`. The normaliser links it via
`supersedes_event_id`. Projections treat the superseded event as excluded
but retain it. A source event can only be superseded by the **same source**.

## 5. Validation rules (normaliser)

Hard-fail → quarantine (raw preserved, canonical rejected):

- Unknown `event_type`, `station`, or unregistered `source.system`.
- Missing required reference for the type class.
- `event_time` unparsable or > 60s in the future.
- Duplicate `(source.system, event_id)` → treated as **idempotent replay**
  (return existing, not quarantine).

Soft-fail → stored with `confidence = UNKNOWN` + `attributes.quality_flags`:

- Bag reference unseen AND event is not journey-start type → flagged
  `UNRESOLVED_BAG`.
- Event ordering anomaly detected at projection time (not normaliser).

## 6. Schema versioning

- `packages/contracts` ships `v1/` Pydantic models.
- Minor/patch versions may add optional fields and new enum members.
- Breaking changes → `v2/` models; consumers must accept both during
  migration windows (dual-read, write newest).
- Every stored `canonical_event.schema_version` records what wrote it.

## 7. Internal (non-ingested) events

Domain events on `outbox.internal.v1` reuse the envelope minus `source`:

`CASE_OPENED`, `CASE_STATUS_CHANGED`, `CASE_ASSIGNED`, `TASK_CREATED`,
`TASK_ESCALATED`, `RISK_ASSESSED`, `CASE_RESOLVED`, `OUTCOME_VERIFIED`.
These drive notifications, SSE fan-out and analytics projections.
