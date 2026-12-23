# BagFlow backend

FastAPI + SQLAlchemy 2 (async) event-driven backend on **PostgreSQL + Kafka
(Redpanda) + Redis**. Spec lives in `docs/backend/`.

## Quickstart (real topology)

```bash
docker compose up -d postgres redpanda redis
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # Windows
cp .env.example .env   # then set:
#   DATABASE_URL=postgresql+asyncpg://bagflow:bagflow@localhost:5432/bagflow
#   BROKER_BACKEND=kafka   BROKER_BOOTSTRAP=localhost:19092
#   EMBEDDED_CONSUMER=0
alembic upgrade head
.venv/Scripts/python -m bagflow.simulation.seed

# three processes, three shells:
make run-api        # uvicorn bagflow.apps.api.main:app → :8000/docs
make run-consumer   # python -m bagflow.apps.consumer.main
make run-worker     # python -m bagflow.apps.worker.main
```

## Zero-infra mode (tests / quick demos)

Default `.env.example` settings (`DATABASE_URL=sqlite+aiosqlite:///./var/bagflow.db`,
`BROKER_BACKEND=memory`, `EMBEDDED_CONSUMER=1`) run the entire pipeline
inside the API process — same code paths, no containers:

```bash
alembic upgrade head
.venv/Scripts/python -m bagflow.simulation.seed
.venv/Scripts/python -m uvicorn bagflow.apps.api.main:app --port 8000
```

## Tests / lint / simulation

```bash
make test        # 91 tests: unit, integration, security, resilience
make lint        # ruff
make sim         # end-to-end scenario against a running API
.venv/Scripts/python -m bagflow.simulation.benchmark   # → docs/benchmarks/
```

## Key entry points

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/auth/login` · `POST /auth/refresh` | JWT access + rotating refresh |
| `POST /api/v1/integrations/events` | source-authed event ingest |
| `POST /api/v1/integrations/import` | CSV/JSON bulk import |
| `GET /api/v1/bags` · `/bags/{tag}/journey` | bag lookup + milestone timeline |
| `GET /api/v1/flights/{id}/transfer-summary` | per-flight risk picture |
| `GET /api/v1/recovery-cases` · `PATCH …` | ops queue + case workflow |
| `GET /api/v1/analytics/*` | transfer / recovery / quality / risk / handoff-latency |
| `GET /api/v1/events/stream` | SSE live updates |
| `GET /metrics` | Prometheus |
| `GET/POST /api/v1/admin/*` | stations, sources, users, teams, audit, rebuild |
