# ADR-015: SQLite + memory broker + embedded consumer for dev/test

**Status:** accepted (Phase 1, recorded Phase 5)

## Context

Doc 17 targets Postgres + Redpanda + Redis via Docker Compose, but the
primary development environment has no Docker. The pipeline still needs
to run end-to-end locally and in CI.

## Decision

- SQLite via `aiosqlite` for dev/test (`var/bagflow.db`); Postgres via
  the same `DATABASE_URL` in deployed environments. Portable column
  types (`UTCDateTime`, `JsonB`, UUID) keep ORM code dialect-agnostic.
- `InMemoryBroker` implements the same `EventBroker` protocol as the
  Kafka backend — topics, consumer groups, and message shape are
  identical.
- `embedded_consumer` runs consumer + worker + SSE wiring inside the
  API process when the broker is memory — one process demonstrates the
  entire event-driven pipeline.

## Consequences

- Zero-infrastructure `make test` and live demos; the same modules run
  as separate processes against real infra unchanged.
- Known divergence: SQLite serialisation quirks (session expiry on
  rollback — ADR-012), weaker concurrent-write behaviour, and no
  DB-level grant enforcement for audit append-only (mitigated by an
  ORM listener; production relies on role grants per doc 14 §5).
- The broker seam is protocol-level, so the embedded topology is a dev
  convenience, not an architectural commitment.
