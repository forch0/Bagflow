# 13 — Synthetic Simulation

Repeatable demo + test data without real airport systems (spec §17).
The simulator emits canonical-format events through the **real ingestion
pipeline** — nothing is injected into tables directly.

## 1. Scenario config (defaults per spec §17)

```yaml
scenario: demo-ba081
station: LHR
onward_flight: {number: BA081, scheduled_departure: "19:45+00:00"}
transfer_bags: 184
normal_bags: 172
exception_bags:
  missing_transfer_event: 8      # never receive BAG_TRANSFER_RECEIVED
  incomplete_sequence: 4         # gaps/contradictions
start_offset_min: -55            # T-55 to departure at sim start
speedup: 60                      # 1 sim-minute per real second
seed: 42
```

Deterministic: same `seed` → same bag set, same event plan. Sim clock is
the injected `Clock` — deadlines/cut-offs follow the sim time.

## 2. Event plan

1. Seed flights: inbound BA247 (arrived T-90→T-55 window) + BA081.
2. For 172 normal bags: emit full milestone chain at realistic intervals.
3. For 8 bags: all milestones except `BAG_TRANSFER_RECEIVED` withheld.
4. For 4 bags: inject anomalies — `BAG_SORTED` without `RECEIVED`
   (contradiction), `BAG_UNLOADED` only (gap), duplicated delivery event,
   late-arriving event (event_time 8m stale).
5. Publish `FLIGHT_DELAY_UPDATED` at T-40 (ETD +10m) to exercise
   re-assessment.
6. Operators work the queue (demo or scripted) — tasks ack/complete.
7. At cut-off: `BAG_LOADING_CONFIRMED` for most flagged bags (varies by
   seed), none for a scripted minority → `MISSED_CONNECTION` path +
   `ALTERNATIVE_RECOVERY` task for at least one.
8. Emit after-action summary via analytics endpoints.

## 3. Chaos variants (for resilience tests, spec §19)

`--chaos` profile adds: broker restart mid-run, 2% duplicate re-delivery,
1% malformed payloads (→ quarantine), one source stalled 5 min (→
STALE → confidence degradation), worker kill + resume.

## 4. Demo success criteria (acceptance)

- [ ] All 184 bags accounted for.
- [ ] Exactly the intended 12 exceptions flagged at configured threshold.
- [ ] Zero duplicate cases from duplicate events.
- [ ] Out-of-order events produce correct `OUT_OF_ORDER`/`CONTRADICTED`
      milestones, not corruption.
- [ ] Late event re-sorts timeline and emits a new assessment.
- [ ] Every case has owner or explicit `UNASSIGNED`.
- [ ] Every state change has `case_event` + `audit_record`.
- [ ] `RECOVERED` only via `BAG_LOADING_CONFIRMED` evidence.
- [ ] Delayed feed shows as reduced confidence, not missing bag.

## 5. Seed data

`make seed` (or `python -m simulation.seed`):

- 1 org each: airline, airport operator, handler, platform admin.
- Stations: LHR (+ one spare for cross-station scoping tests).
- Users: one per role (documented dev passwords).
- Teams: `Transfer Team A/B`, `Ramp`, `Supervision` at LHR.
- Sources: `synthetic_brs`, `synthetic_bhs`, `mock_flight_provider`,
  `mock_handler_tasks`.
- Playbook: default LHR playbook from 08 §2.

## 6. Labels for future ML

Every simulated outcome is written to `simulation_labels` (bag, was_missed,
intervention_done, features snapshot). Kept strictly separate from
analytics — synthetic labels must never be presented as real-world model
performance (spec §8.2).
