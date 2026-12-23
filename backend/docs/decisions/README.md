# Decision records

ADR-001 through ADR-010 are recorded in `docs/backend/01-architecture.md`
§6 and cover the foundational choices (modular monolith, Redpanda,
append-only events, outbox, rules-first risk, SSE, UUIDv7, dual
timestamps, object-store payloads, immutable assessments).

Records from ADR-011 onward are written during Phase 5 (hardening) as
they were taken.

| ADR | Decision |
|-----|----------|
| [011](011-in-memory-rate-limiting.md) | In-process rate limiting for MVP; Redis token bucket later |
| [012](012-dedup-pre-check.md) | Dedup pre-check over savepoint-per-item on ingest |
| [013](013-refresh-token-rotation.md) | Rotating refresh tokens with family revocation on reuse |
| [014](014-rebuild-is-refold.md) | Projection rebuild = re-fold, not a separate replay path |
| [015](015-dev-runtime-shape.md) | SQLite + memory broker + embedded consumer for dev/test |
