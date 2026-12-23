# ADR-012: Dedup pre-check over savepoint-per-item on ingest

**Status:** accepted (Phase 1, recorded Phase 5)

## Context

Batch ingest must be idempotent on `(source_system_id, source_event_id)`
while still accepting the good items around a duplicate. The first
implementation wrapped each item in a SAVEPOINT and caught the unique
constraint — on SQLite + aiosqlite a failed flush poisoned the session
(duplicate expired loaded objects; subsequent items saw a broken
transaction) and produced 500s under real load.

## Decision

`ingest_batch` now pre-checks the dedup key with a SELECT before
inserting, commits per item, and keeps the unique constraint as a race
backstop with an explicit rollback. Duplicates are reported as
`DUPLICATE` in the batch response, never as errors.

## Consequences

- One extra indexed SELECT per item — cheap at MVP scale; the unique
  index makes it O(log n).
- A true race between pre-check and insert still resolves correctly:
  the constraint fires, the item rolls back, is reported DUPLICATE.
- Applies symmetrically to redeliveries after a broker restart and to
  upstream at-least-once producers — doc 16 §3's "duplicate messages"
  scenario is covered at intake, not just at the consumer.
