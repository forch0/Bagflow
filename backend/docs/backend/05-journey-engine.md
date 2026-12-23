# 05 — Journey Engine

Maintains each bag's reconstructed journey: an **event-derived operational
view**, not a claim of continuous physical tracking (spec §6, Module B).

## 1. Inputs / outputs

- **In:** canonical events (consumer pipeline), flight context changes.
- **Out:** updated `bag_journey` rows, `expected_next_event_type`,
  `data_quality`, milestone projections; journey-update triggers for the
  risk engine.

## 2. Journey creation

A `BagJourney` is opened when a bag is associated with a connection:

1. `BAG_ACCEPTED`/`BAG_LOADED` on an inbound flight whose schedule has an
   onward flight for the same `journey_reference`, or
2. an explicit `journey_reference` mapping (simulator seeds both flights).

Resolution order for `bag_reference` → `bag_id`:
exact match → create `Bag` on first `BAG_ACCEPTED`/`BAG_LOADED` →
else create `Bag` with `UNRESOLVED_BAG` flag (event still stored; bag may
be reconciled later when the accepting event arrives late).

## 3. Expected milestone sequence

The journey is compared against a configurable milestone template per
station (`station_process_config.transfer_milestone_windows`):

```json
{
  "milestones": [
    {"type": "BAG_UNLOADED",            "due_min_after_inbound_arrival": 20},
    {"type": "BAG_TRANSFER_DELIVERED",  "due_min_after_prev": 15},
    {"type": "BAG_TRANSFER_RECEIVED",   "due_min_after_prev": 10},
    {"type": "BAG_SORTED",              "due_min_after_prev": 15},
    {"type": "BAG_SENT_TO_LOADING",     "due_min_before_cutoff": 15},
    {"type": "BAG_LOADING_CONFIRMED",   "due_min_before_cutoff": 0}
  ]
}
```

From inbound `estimated_arrival_at`/actual and the outbound
`baggage_cutoff_at`, the engine computes an **expected window** per
milestone. The projection exposes per-milestone status:

| Milestone status | Meaning |
|------------------|---------|
| `CONFIRMED` | matching canonical event exists |
| `PENDING` | not yet due |
| `DUE` | within window, awaiting event |
| `OVERDUE` | window passed, no event |
| `OUT_OF_ORDER` | event arrived but a predecessor is missing |
| `CONTRADICTED` | conflicting events (e.g. received after sorted) |
| `WAIVED` | milestone not applicable (correction/config) |

## 4. Projection behaviour

On each new canonical event for the journey:

1. Insert into ordered timeline (sort `event_time`, tie `ingested_at`).
2. If `is_correction`/`supersedes`, mark predecessor excluded, re-evaluate
   affected milestones.
3. Recompute `last_confirmed_event_id` (latest `SOURCE_CONFIRMED`,
   non-superseded, bag-scoped event).
4. Recompute `expected_next_event_type` = first non-`CONFIRMED` milestone.
5. Detect anomalies → `data_quality` + quality flags:
   - `OVERDUE` milestones,
   - ordering violations,
   - contradictions,
   - `ingested_at − event_time` lag per event.
6. Update `journey_status` (see §5).
7. Emit a **risk re-evaluation trigger** (`NEW_EVENT`) when any of:
   milestone state changed, new last-confirmed event, contradiction found,
   or a terminal/outcome event arrived.

## 5. Journey status

```
EXPECTED ──▶ IN_PROGRESS ──▶ AT_RISK ──▶ RECOVERED
                 │              │
                 └──(source outcome / cut-off)──▶ MISSED ──▶ CLOSED
```

| Status | Driver |
|--------|--------|
| `EXPECTED` | created, no events yet |
| `IN_PROGRESS` | ≥1 transfer-relevant confirmed event |
| `AT_RISK` | latest assessment ≥ case-open threshold (set by risk engine) |
| `RECOVERED` | `BAG_LOADING_CONFIRMED` on outbound flight |
| `MISSED` | `BAG_CONNECTION_MISSED`, or cut-off passed w/o loading + flight departed |
| `CLOSED` | administrative close |

`AT_RISK → IN_PROGRESS` can regress when new evidence lowers risk —
status reflects the *current* assessment.

## 6. Data quality scoring (per journey)

`data_quality` roll-up, worst-of:

| Quality | Conditions |
|---------|------------|
| `GOOD` | all due milestones confirmed, no flags |
| `DEGRADED` | 1 overdue milestone, or lag above warn threshold, or 1 contradiction |
| `POOR` | ≥2 overdue/contradictions, or no confirmed event at all while inbound landed |

Quality flags (stored on journey, exposed to UI/risk):
`MISSING_TRANSFER_EVENT`, `INCOMPLETE_SEQUENCE`, `CONTRADICTORY_EVENTS`,
`STALE_SOURCE`, `UNRESOLVED_BAG`, `LATE_ARRIVAL`.

## 7. Replay & rebuild

Projections are pure functions of the canonical event store →
`POST /api/v1/admin/journeys/rebuild` (Admin) re-runs projection for a
journey/flight/time-range. Used for defect investigation and after rule
changes. Case history is preserved; rebuild only refreshes journey state
and emits a new assessment (never edits old ones).

## 8. Journey read model

`GET /api/v1/bags/{id}/journey` returns:

```json
{
  "journey_id": "...",
  "bag_reference": "BAG-SYN-000184",
  "status": "AT_RISK",
  "data_quality": "DEGRADED",
  "quality_flags": ["MISSING_TRANSFER_EVENT"],
  "inbound_flight": {"number": "BA247", "eta": "..."},
  "outbound_flight": {"number": "BA081", "etd": "...", "cutoff": "..."},
  "last_confirmed_event": {"type": "BAG_UNLOADED", "event_time": "...",
                            "confidence": "SOURCE_CONFIRMED"},
  "expected_next_event": "BAG_TRANSFER_RECEIVED",
  "milestones": [
    {"type": "BAG_UNLOADED", "status": "CONFIRMED", "event_id": "..."},
    {"type": "BAG_TRANSFER_RECEIVED", "status": "OVERDUE",
     "expected_by": "...", "minutes_overdue": 6}
  ],
  "open_case_id": "..."
}
```
