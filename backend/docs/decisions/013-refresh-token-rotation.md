# ADR-013: Rotating refresh tokens with family revocation

**Status:** accepted (Phase 5)

## Context

Doc 09 §1 specifies 15-minute access tokens + 12-hour refresh tokens.
A long-lived bearer credential needs a theft story: if a refresh token
leaks, the legitimate user's next refresh and the attacker's replay will
race.

## Decision

`POST /auth/refresh` rotates: each successful call revokes the presented
token and issues a new one in the same `family_id`. Presenting an
already-rotated token revokes the **entire family** and returns 401 —
both the attacker's replay and the user's current token die, forcing a
re-login. Only SHA-256 hashes are stored (`refresh_tokens.token_hash`),
mirroring source-token handling.

## Consequences

- Token reuse is detectable and self-limiting: one race kills the chain.
- A benign race (double-clicked refresh) also kills the family — the
  user re-authenticates. Acceptable per doc 14's fail-safe posture.
- Family revocation uses a single UPDATE scoped by `family_id` — no
  per-token lineage traversal needed.
