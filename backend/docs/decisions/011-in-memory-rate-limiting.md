# ADR-011: In-process rate limiting for MVP

**Status:** accepted (Phase 5)

## Context

Doc 09 §11 requires rate limits: per-source event bucket (100 events/s
sustained, burst 500), per-user 300 req/min, and a stricter 30/min on
case-open and manual-event endpoints plus a login brute-force guard.
Doc 04 §4 specifies a Redis token bucket for production.

## Decision

`shared/ratelimit.py` implements both bucket shapes in-process
(sliding-window deques + token buckets keyed per caller), behind a small
`RateLimiter` interface and a `user_rate_limit()` FastAPI dependency
factory. The per-user middleware limit is keyed on `hash(auth header)`
— no token material is retained in limiter keys.

## Consequences

- Correct for the MVP topology (single API replica, per doc 01 §7).
- Multi-replica deployments must swap the store for Redis behind the
  same interface; semantics (limits, 429 + `Retry-After`, problem
  envelope) are already HTTP-visible and won't change for clients.
- The limiter uses wall-clock `time.monotonic`, not the domain `Clock` —
  rate limiting is an operational concern, not simulation time. Tests
  isolate it via `get_rate_limiter().reset()` in the `stack` fixture.
- `RATE_LIMIT_*` env settings allow per-deployment tuning and test
  overrides without code changes.
