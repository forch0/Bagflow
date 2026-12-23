# 12 — Operational Analytics

Definitions for every metric exposed via `/api/v1/analytics/*` (spec
Module H). The rule that governs all of it: **never attribute fault to a
team solely because its scan was the last recorded** (spec §Module H).

## 1. Transfer performance (`/analytics/transfer-performance`)

| Metric | Definition |
|--------|------------|
| transfer_bags_total | journeys opened in period |
| connection_success_rate | journeys `RECOVERED` / journeys closed |
| missed_connection_rate | journeys `MISSED` / closed |
| flagged_at_risk_rate | journeys with ≥1 HIGH+ assessment / total |
| bags_loaded_on_time | `BAG_LOADING_CONFIRMED` before cut-off / total |

Group-by: `station`, `flight`, `handler` (task team org), `period` (day/week).

## 2. Recovery performance (`/analytics/recovery-performance`)

| Metric | Definition |
|--------|------------|
| time_detect_to_open | `case.opened_at − first HIGH assessment.assessed_at` (median) |
| time_open_to_ack | `acknowledged_at − opened_at` (median) |
| time_to_resolution | `resolved_at − opened_at` (median, by resolution code) |
| ack_within_target_pct | cases acked ≤ `acknowledge_by_at` |
| recovery_rate_intervened | `RECOVERED` / cases with ≥1 completed task |
| unresolved_at_cutoff_pct | cases still non-terminal at cut-off |

## 3. Event quality (`/analytics/event-quality`)

| Metric | Definition |
|--------|------------|
| event_completeness | confirmed milestones / expected milestones |
| duplicate_event_rate | duplicate deliveries / total received |
| delayed_event_rate | events with `ingested − event_time` > threshold |
| source_availability | healthy minutes / expected-active minutes per source |
| quarantine_rate | quarantined / received, by reason code |

## 4. Risk performance (`/analytics/risk-performance`)

Only computed against **verified outcomes** (resolution codes), never
inferred ones:

| Metric | Definition |
|--------|------------|
| alert_precision | cases resolved `MISSED`/`ALTERNATIVE` / all cases opened |
| alert_recall | journeys missed that had a case / all missed |
| false_positive_workload | cases `FALSE_ALARM` + task-minutes on them |
| lead_time | `cutoff − first HIGH assessed_at` on recovered bags |

Spec caution: a false negative is a lost intervention; a false positive
is wasted work. Both are reported, neither is hidden.

## 5. Handoff/bottleneck views

`handoff_latency` = time between consecutive milestone events
(unloaded→delivered→received→sorted→sent→confirmed), aggregated by
station/stage/period. Surfaces *where the process waits* without naming
culprits — teams are shown only where they actually held the task.

## 6. Implementation

- Read models computed on demand in MVP (indexed SQL over
  canonical_event/case/task); materialised hourly rollups table
  (`analytics_rollup`) when dataset grows.
- All endpoints honour the caller's org/station scope (analysts
  read-only, managers org scope).
- Every endpoint returns `data_coverage` metadata: sources included,
  freshness bounds, event counts — analytics without coverage is
  misleading.
