# 06 — Connection Risk Engine

Stage-1 implementation: **deterministic, explainable rules** (spec §8.1).
No probability claims until a calibrated model exists.

## 1. Contract

`evaluate(journey, flight_ctx, station_cfg, now) → ConnectionAssessment`

- Pure function: same inputs → same assessment. Side effects (persist,
  open case) are the caller's.
- Runs in `worker`, triggered by: `NEW_EVENT`, `FLIGHT_UPDATE`,
  `TIME_TICK` (periodic, default 60s for journeys within 2h of cut-off),
  `MANUAL` (controller requests reassessment).
- Every evaluation appends an immutable `connection_assessment` row —
  never updates. The case engine consumes the latest.

## 2. Inputs

| Input | Source |
|-------|--------|
| Milestone statuses | journey projection (05) |
| Last confirmed event + age | journey |
| Time to outbound `baggage_cutoff_at` | flight context |
| Inbound arrival (sched/est/actual) | flight context |
| MCT + transfer windows | `station_process_config` |
| Source health / feed lag | integrations module |
| Open case / in-flight tasks | case engine (affects feasibility) |
| Historical processing-time distribution | analytics table (optional factor) |

## 3. Scoring model (RULES_V1)

Score 0–100 = weighted sum of rule contributions, capped at 100.
Default weights live in `station_cfg.risk_thresholds` and are tunable
without deploys.

| Rule | Condition | Contribution |
|------|-----------|--------------|
| R1 `CUTOFF_PRESSURE` | `time_to_cutoff < 15m` → +40; `< 30m` → +20; `< 45m` → +10 | time |
| R2 `MISSING_TRANSFER_EVENT` | a `DUE`/`OVERDUE` milestone with no event | +25 (+10 per extra, max +40) |
| R3 `INBOUND_DELAY` | inbound arrived/est. > 15m late | +15 |
| R4 `INCOMPLETE_SEQUENCE` | `OUT_OF_ORDER`/`CONTRADICTED` milestones | +15 |
| R5 `NO_CONFIRMED_EVENT` | inbound landed, zero confirmed bag events | +20 |
| R6 `STALE_SOURCE` | relevant source `DEGRADED/STALE/DOWN` | +10 (confidence ↓, not proof) |
| R7 `FEASIBILITY_MARGIN` | remaining slack vs station median transfer time < 0 | +20 |
| R8 `RECOVERY_IN_PROGRESS` | active task on open case | −15 (mitigation) |

Categories: `LOW` 0–24, `ELEVATED` 25–49, `HIGH` 50–74, `CRITICAL` 75–100.
Case-open threshold default: `HIGH`.

## 4. Explainability

`contributing_factors` is a structured reason list — the API and UI render
it verbatim:

```json
[
  {"code": "MISSING_TRANSFER_EVENT", "weight": 25,
   "detail": "BAG_TRANSFER_RECEIVED expected by 18:32Z, not recorded",
   "evidence": {"milestone": "BAG_TRANSFER_RECEIVED"}},
  {"code": "CUTOFF_PRESSURE", "weight": 20,
   "detail": "27 minutes to loading cut-off (19:15Z)"},
  {"code": "STALE_SOURCE", "weight": 10,
   "detail": "transfer BHS feed lagging ~4 min"}
]
```

Every factor links to the event/milestone/source that produced it
(spec: "traceable to their input evidence").

## 5. Data confidence

Separate from score — a high score on stale data must look different:

| Confidence | Condition |
|------------|-----------|
| `HIGH` | all sources `HEALTHY`, no quality flags |
| `MEDIUM` | any source `DEGRADED`, or minor lag, or 1 flag |
| `LOW` | source `STALE/DOWN`, `POOR` journey quality, or contradiction |

`LOW` confidence can **raise** a category when the missing evidence is
itself the risk driver, but the assessment must say why (R6 factor) —
never silently.

## 6. Review deadline

`review_deadline_at = min(cutoff − 10m, now + 15m)` by default — the time
by which a human should have looked. Drives queue ordering and escalation.

## 7. Priority vs risk

The case engine (07) maps score → priority using **feasibility**, not
score alone (spec §8.3):

```
recoverable = time_to_cutoff > station_min_intervention_time (default 20m)

CRITICAL & recoverable   → P1_CRITICAL
CRITICAL & !recoverable  → P2_HIGH  (different playbook: alt-recovery path)
HIGH   & recoverable     → P2_HIGH
HIGH   & !recoverable    → P3_MEDIUM
ELEVATED                 → P3_MEDIUM
LOW                      → no case
```

## 8. Recalculation triggers & hysteresis

- Re-evaluate on every trigger; emit assessment.
- To avoid category flapping, crossing **down** a category requires the
  new score to be ≥5 points below the boundary that raised it.
- `AT_RISK → IN_PROGRESS` regression is allowed when evidence resolves.

## 9. Stage-2 seam (future ML)

`assessment_method` + `model_version` columns exist now. A future model
must: fall back to RULES_V1 on low model confidence; write
`estimated_miss_probability` only when calibrated; keep `contributing_factors`
populated (spec §8.2 model requirements). Training on synthetic data and
reporting it as real-world accuracy is explicitly prohibited.
