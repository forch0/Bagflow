# Benchmarks

`make bench` (or `python -m bagflow.simulation.benchmark --bags N`) runs
the synthetic generator through the real pipeline in-process — seed →
`ingest_batch` → consumer drain — and records throughput in
`latest.json`.

## Recorded: 2026-12-23 — 1,840 bags (10× the demo scenario)

Environment: Windows dev box, SQLite (`var/bench.db`), memory broker,
embedded consumer, FS payload store — i.e. the *dev* topology, not the
Postgres/Kafka deployment target.

| Metric | Value |
|--------|-------|
| Events offered | 14,701 |
| Intake throughput | **30.4 events/s** (483s) |
| Pipeline throughput (normalise→project→assess→audit→outbox) | **0.7 events/s** |
| Canonical events | 14,701 (1:1 with accepted) |
| Journeys | 1,840 |
| Assessments | 5,521 (≈3/journey) |
| Cases auto-opened | 1,840 |
| Playbook tasks | 3,358 |
| Quarantined / duplicates | 0 / 1 (intentional) |

## Reading the numbers

- **Intake (~30/s)** is bounded by per-item commits + payload-store
  writes; each `RawEvent` commits individually to keep partial batches
  durable (ADR-012).
- **Pipeline (~0.7/s)** is bounded by the serial consumer: one session
  per message, a full journey re-fold per event, and a synchronous
  assess → case-engine → audit → outbox chain. This is the honest cost
  of the correctness model (order-tolerant re-fold + append-only
  evidence) on SQLite.
- Neither number is a Postgres/Kafka target — doc 17's deployment
  posture (broker lanes, consumer groups, connection pooling) is where
  parallel throughput comes from.

## Analytics rollup decision

Deferred: the four analytics endpoints are aggregate scans that return
in interactive time at this scale (~15k events, ~5.5k assessments).
Materialise `analytics_rollup` when the dataset or the read path
demands it — Phase 5 scoped rollups "if query cost demands"; it
doesn't yet.
