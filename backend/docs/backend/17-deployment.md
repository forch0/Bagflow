# 17 — Environments & Deployment

## 1. Local dev (Docker Compose)

```yaml
services:
  api:        # uvicorn apps.api:app --reload        :8000
  consumer:   # python -m apps.consumer
  worker:     # python -m apps.worker
  postgres:   # postgres:16                            :5432
  redpanda:   # single-node                            :9092 / :9644
  redis:      # redis:7                                :6379
  minio:      # raw payload store                      :9000/:9001
  otel-collector, prometheus, grafana:  # observability :3000
```

`make up` → infra + migrate + `make seed`. `make sim` → runs §13 scenario.
`make test` → unit; `make test-integration` → containers.

## 2. Configuration (env vars, never defaults in code)

| Var | Purpose |
|-----|---------|
| `DATABASE_URL` | Postgres DSN |
| `BROKER_BOOTSTRAP` | Redpanda/Kafka |
| `REDIS_URL` | cache/pubsub/locks |
| `S3_ENDPOINT/BUCKET/KEY/SECRET` | raw payload store |
| `JWT_SECRET`, `JWT_ALG` | auth signing |
| `ENV` | `dev` \| `test` \| `prod` |
| `LOG_LEVEL`, `OTEL_ENDPOINT` | observability |
| `SIM_SEED`, `SIM_SPEEDUP` | simulation |

Domain tunables (thresholds, windows, escalation policy) live in
`station_process_config`/`playbook` rows — changed via admin API, not
redeploys.

## 3. Migrations

Alembic, linear history, `alembic upgrade head` on deploy before rolling
out app pods. Rollback = prior revision; never hand-edit applied
migrations. Enum additions via `ALTER TYPE ... ADD VALUE` in their own
migration (non-transactional).

## 4. Process topology

| Process | Replicas (dev) | Notes |
|---------|----------------|-------|
| api | 1 | stateless; SSE via Redis fan-out |
| consumer | 1 | consumer group per lane; scale by partition later |
| worker | 1 | scheduler (risk ticks, sweeps, outbox relay) Redis-locked for singleton jobs |

## 5. Bootstrap order

1. Postgres migrate → 2. broker topics (`raw.events.v1`,
   `canonical.events.v1`, `dlq.events.v1`, `outbox.internal.v1`)
   → 3. seed orgs/stations/sources → 4. api/consumer/worker
   → 5. simulation optional.

## 6. Environments

| Env | Purpose | Data |
|-----|---------|------|
| dev | local Compose | synthetic only |
| test | CI ephemeral (testcontainers) | synthetic |
| prod (future) | pilot deployment | real events — gated by spec §14 review |

## 7. Backup & restore (documented, tested)

- Postgres: daily `pg_dump` + WAL archiving (prod); restore drill is a
  runbook item.
- Object store: raw payloads versioned bucket.
- Recovery acceptance: given events retained, all projections rebuild —
  the event log is the system's memory.
