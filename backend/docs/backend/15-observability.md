# 15 — Observability

## 1. Signals

| Signal | Stack |
|--------|-------|
| Structured logs | JSON lines, `loguru` or stdlib+formatter; stdout → collector |
| Metrics | Prometheus client, `/metrics` per process |
| Traces | OpenTelemetry SDK → OTLP collector (Grafana/Jaeger in dev stack) |
| Health | `/health/live`, `/health/ready` per process |

## 2. Logging contract

Every log line carries: `ts`, `level`, `service`, `correlation_id`,
`entity` refs where relevant (`case_id`, `journey_id`, `source_id`).

**Denylist (never logged):** `bag_tag_reference` (log `bag_id`),
`journey_reference` value, auth tokens/passwords, raw payload bodies,
personal data.

Key events at INFO: event ingested, quarantined, assessment emitted,
case transition, task transition, escalation fired, verification outcome.

## 3. Metrics (minimum set)

```
ingestion_events_total{source,result=accepted|duplicate|quarantined}
ingestion_event_lag_seconds{source}               (histogram)
consumer_lag{topic,partition}
risk_assessments_total{category,method}
risk_evaluation_duration_seconds
cases_open_total{priority}
case_transitions_total{from,to,actor_type}
tasks_overdue_total{team_type}
escalations_total{reason}
notifications_total{channel,status}
api_request_duration_seconds{route,status}
db_pool_in_use / redis_ops_total / broker_publish_errors_total
```

## 4. Tracing

Trace spans: HTTP request → service → DB; consumer: broker-read →
normalise → project → emit. `correlation_id` spans broker boundaries via
message headers. Sampling: 100% in dev, head-based 10% default in prod.

## 5. Health model

`/health/ready` checks: DB ping, broker produce/consume probe, Redis
ping, object-store HEAD. Degraded dependency → 503 ready (live stays
200). Per-source health is a domain signal (04 §7), not infra health.

## 6. Dashboards (dev Grafana)

- Ops pipeline: ingest rate, lag, quarantine, consumer lag.
- Domain: open cases by priority, escalations/min, assessments by
  category.
- Data health: per-source freshness and duplicate rates — mirrors the
  product's own integration-health screen.

## 7. Alerting (dev defaults)

- consumer lag > 60s; quarantine rate > 5%; source STALE while flights
  active; outbox backlog > 5m; SSE fan-out failures.
