# BagFlow

B2B aviation ops backend for transfer-bag recovery (see `backend/docs/`).

## Layout

- `backend/` — FastAPI service (see `backend/README.md` for quickstart)
- `frontend/` — ops console UI (Next.js + TypeScript)

## Quickstart

```bash
cd backend
cp .env.example .env          # defaults run fully in-process (SQLite + memory broker)
docker compose up -d postgres redpanda redis   # optional: real infra
alembic upgrade head
.venv/Scripts/python -m bagflow.simulation.seed
.venv/Scripts/python -m uvicorn bagflow.apps.api.main:app --port 8000
# with kafka: run consumer + worker as separate processes
```
