# 10 — Authentication & RBAC

## 1. Roles

From spec §5 — stored as `user_role` rows with optional scope:

| Role | Typical user |
|------|--------------|
| `CONTROLLER` | Baggage operations controller |
| `TRANSFER_AGENT` | Transfer baggage agent |
| `HANDLER_SUPERVISOR` | Ground-handling supervisor |
| `STATION_OPS_MANAGER` | Airline station ops manager |
| `ANALYST` | Airport operations analyst |
| `ADMIN` | System administrator / integration engineer |

## 2. Scoping

Every role grant carries optional scope dimensions:

- `organisation_id` — always implicit (user's org)
- `scope_station_id` — restrict to one station (null = all org stations)
- `scope_area` — terminal / transfer zone

Enforcement: a request is permitted when the user's **role grants the
capability** AND the **target entity intersects the grant's scope**
(org must match; station/area must match when the grant sets them).

## 3. Capability matrix

| Capability | CONTROLLER | TRANSFER_AGENT | HANDLER_SUPERVISOR | STATION_OPS_MANAGER | ANALYST | ADMIN |
|---|---|---|---|---|---|---|
| View cases | station scope | assigned only | team scope | org scope | read-only | yes |
| Create case | yes | configurable | team scope | no | no | yes |
| Assign/reassign | yes | no | team scope | no | no | yes |
| Update task progress | yes | yes (assigned) | yes (team) | no | no | yes |
| Approve consequential action | local policy | local policy | local policy | no | no | no by default |
| View analytics | yes | limited (own stats) | team scope | org scope | yes | yes |
| View audit | scope-limited | own cases | team scope | read-only | read-only | yes |
| Manage integrations/config | no | no | no | no | no | yes |
| Manage users/teams | no | no | team membership | no | no | yes |
| Manual operational event | yes | yes | yes | no | no | no |
| Quarantine reprocess | no | no | no | no | no | yes |

Matrix is the **default**; per-org overrides live in
`organisation.policy_overrides jsonb` (capability → role changes) applied
at authorisation time — never hard-code bypasses.

## 4. Enforcement points

1. **Route dependency:** `require("cases:assign")` checks capability.
2. **Scope filter:** every list query injects org + station/area filters —
   cross-tenant reads are impossible by construction, not by convention.
3. **Row-level ownership:** agents see `assigned_user_id = self OR
   assigned_team ∈ my teams`.
4. **Action guards:** state-machine transitions re-check role at commit.
5. **Field masking:** `bag_tag_reference` shown in full only to
   operational roles; analysts see `BAG-…184` masked.
   `journey_reference` masked outside operational roles.

## 5. Authn mechanics

- Passwords: Argon2id. Refresh tokens: rotating, hashed at rest, reuse
  detection revokes the chain.
- Token claims must re-verify `user.status = ACTIVE` per request on
  state-changing endpoints (cheap cached check).
- Failed logins: per-account exponential backoff + audit.
- Service accounts (sources, workers) are `SourceSystem`/internal creds,
  not user tokens.

## 6. Privileged-action audit

All of the following write audit records with actor + reason:
assignments, escalations, manual case opens, resolves, admin overrides,
config changes, quarantine reprocessing, projection rebuilds.
