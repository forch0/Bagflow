# 14 — Security, Privacy & Safety

Security is a design constraint, not a deployment afterthought (spec §14).

## 1. Threat model (MVP-relevant)

| Threat | Control |
|--------|---------|
| Cross-tenant data access | org-scoped queries enforced in data layer; scope intersection checked per grant (10 §2) |
| Role escalation | server-side capability checks on every transition; no client-trusted role hints |
| Forged source events | per-source credentials; source id from token, not payload |
| Replay of commands | `Idempotency-Key` + unique source dedup |
| Credential leak | secrets only in env/secret store; never in repo/logs; tokens hashed at rest |
| Audit tampering | append-only table, app role lacks UPDATE/DELETE |
| Data exfiltration via logs | structured logs with field denylist (`bag_tag_reference`, auth material, pax refs) |
| Injection | Pydantic schema enforcement; parameterised SQL only (SQLAlchemy) |
| Abuse/DoS | per-source + per-user rate limits; body size caps; batch caps |
| Dependency vulns | `pip-audit` + container scanning in CI |

## 2. Privacy controls

- **Data minimisation:** no passenger names/profiles. `journey_reference`
  is pseudonymous; mapping to a person lives in airline systems, not here.
- **Field masking:** `bag_tag_reference` masked for non-operational roles.
- **Raw payload isolation:** object store behind separate ACL; access
  logged; not inline in API responses.
- **Retention:** per-org policies (`retention.events_days`,
  `audit.retention_days`); deletion jobs audited; deletion of a
  `journey_reference` cascade supported for erasure requests.
- **Jurisdiction hooks:** all timestamps UTC; region tags on org to scope
  residency later.

## 3. Operational safety

| Requirement | Implementation |
|-------------|----------------|
| No physical control | no code path writes to BHS/sorter/loader interfaces — none exist in MVP |
| Human approval | consequential transitions guarded by capability + explicit reason |
| Staleness honesty | `data_confidence`, `last_event_at`, source health in every relevant response |
| Fail-safe | source down → confidence LOW, never auto-resolve or auto-clear |
| Evidence-verified outcomes | `RECOVERED` needs authoritative event (11 §4) |
| Bounded autonomy | system actors only perform: escalations, deadline transitions, outcome marking from source evidence — all audited as `SYSTEM`/`RULE` |

## 4. Security tests (must exist — spec §19)

Cross-tenant read/write attempts, role-escalation attempts on transitions,
unauthorised assignment, bad source creds, audit-tamper attempts (verify
UPDATE/DELETE rejected), log denylist verification, rate-limit trips,
idempotency-key confusion.

## 5. Deployment security

TLS everywhere (incl. broker), at-rest encryption via infra defaults,
secrets from env only, container runs non-root, least-privilege DB roles
(`app`, `app_audit`, `migrator`, `readonly_analytics`).
