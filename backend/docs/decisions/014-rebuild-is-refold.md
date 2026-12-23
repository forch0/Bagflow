# ADR-014: Projection rebuild = re-fold, not a separate replay path

**Status:** accepted (Phase 5)

## Context

Doc 09 §9 specifies `POST /admin/journeys/rebuild`, and doc 16 §3's
resilience matrix requires that a full replay "produces identical
projection; new assessment appended."

## Decision

There is no separate replay implementation. `project_journey` is already
a complete, order-tolerant re-fold of a journey's canonical events — the
projection was built to converge regardless of arrival order, so
rebuilding is calling it again plus appending a `REPLAY`-triggered
assessment per live journey. Terminal journeys skip re-assessment
(their outcome is evidence-decided); all journeys re-project.

## Consequences

- Replay can't drift from the live path — it *is* the live path. That
  is the strongest possible correctness guarantee for doc 16's
  "identical projection" assertion.
- The endpoint is safe to run repeatedly: projection is idempotent, and
  each run appends at most one assessment per live journey (audited as
  `PROJECTION_REBUILT`).
- Scope selection (journey / flight / station) is required — no global
  rebuild footgun.
