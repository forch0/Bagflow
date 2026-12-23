# 16 — Testing Strategy

Maps to spec §19. Stack: `pytest`, `pytest-asyncio`, `testcontainers`
(Postgres, Redpanda, Redis, MinIO), `freezegun`/virtual `Clock`, `httpx`
for API tests, factory_boy fixtures.

## 1. Unit tests (fast, no infra)

- **Contracts:** every canonical event type validates; bad envelopes
  rejected; unknown enum member rejected; schema_version enforced.
- **Normaliser:** each adapter mapping; correction/supersede linking;
  hard vs soft failures.
- **Risk engine (RULES_V1):** one test per rule firing; weight sums;
  category boundaries incl. hysteresis; confidence downgrade on stale
  source; factor list contents + evidence refs.
- **State machines:** all legal transitions for case + task; every
  illegal transition rejected; `RECOVERED` unreachable without evidence.
- **Idempotency:** key replay returns stored response; conflicting key
  → 409; source dedup by `(source, event_id)`.
- **RBAC:** capability matrix exhausted; scope intersection logic.

## 2. Integration tests (testcontainers)

- Broker → consumer → canonical store end-to-end.
- Consumer → journey projection incl. out-of-order & late events.
- Projection → risk engine → case open (assert assessment + case + task
  + audit + outbox all committed).
- Case API lifecycle: open→ack→assign→work→verify→resolved.
- Escalation sweeper on virtual clock.
- SSE fan-out on domain events.
- Quarantine → reprocess → canonical event appears.

## 3. Resilience tests

From spec §19 — each is a scripted scenario, most via chaos profile (13 §3):

| Scenario | Assert |
|----------|--------|
| Duplicate messages | no duplicate events/cases/tasks |
| Out-of-order events | milestones correct; late re-sort triggers reassessment |
| Missing events | flagged `MISSING_*`, risk rises, case opens — never auto-"lost bag" |
| Malformed payloads | quarantined, pipeline unaffected |
| Source outage | health STALE→DOWN; confidence degrades; other sources continue |
| Broker restart | consumer resumes; no event loss |
| Worker restart mid-sweep | Redis lock hands off; transitions not double-applied |
| DB tx failure mid-case-open | no partial case; retry produces single case |
| Full replay | rebuild produces identical projection; new assessment appended |

## 4. Security tests

Matrix in 14 §4. Cross-tenant attempts, escalation attempts, bad creds,
tamper attempts, denylist check, rate limits.

## 5. Demo acceptance suite

`make test-demo` runs the §13 deterministic scenario and asserts the
success criteria checklist — this suite is the definition of "MVP works".

## 6. Conventions

- `tests/unit`, `tests/integration`, `tests/resilience`, `tests/security`.
- Factories for all entities; no shared mutable fixtures.
- Virtual clock everywhere time matters — no real `sleep()`.
- CI gates: unit must be 100% green; coverage target ≥85% on domain
  modules; integration suite on every PR.
