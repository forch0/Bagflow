PY := .venv/Scripts/python
PIP := .venv/Scripts/pip

.PHONY: install up seed run-api run-consumer run-worker sim bench test test-unit test-resilience test-security lint

install:
	python -m venv .venv
	$(PIP) install -e ".[dev]"

up:
	docker compose up -d postgres redpanda redis minio

seed:
	$(PY) -m bagflow.simulation.seed | tee var/source-tokens.txt

run-api:
	$(PY) -m uvicorn bagflow.apps.api.main:app --reload --port 8000

run-consumer:
	$(PY) -m bagflow.apps.consumer.main

run-worker:
	$(PY) -m bagflow.apps.worker.main

sim:
	$(PY) -m bagflow.simulation.runner --api http://localhost:8000 --token-file var/source-tokens.json

bench:
	$(PY) -m bagflow.simulation.benchmark --bags 460

test:
	$(PY) -m pytest -x -q

test-unit:
	$(PY) -m pytest -x -q tests/unit

test-resilience:
	$(PY) -m pytest -x -q tests/resilience

test-security:
	$(PY) -m pytest -x -q tests/security

lint:
	$(PY) -m ruff check src tests
