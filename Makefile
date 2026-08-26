PYTHON ?= python3.12
VENV ?= .venv
PIP := $(VENV)/bin/pip
PY := $(VENV)/bin/python

.PHONY: venv install demo up down test eval lint ingest api

venv:
	$(PYTHON) -m venv $(VENV)
	$(PIP) install -U pip setuptools wheel
	$(PIP) install -e ".[dev]"

install: venv

demo: ingest
	$(PY) scripts/run_demo.py

ingest:
	$(PY) -m services.ingestion.app.pipeline

api:
	$(PY) -m uvicorn apps.api.app.main:app --reload --host 0.0.0.0 --port 8080

up:
	docker compose -f docker-compose.dev.yml up -d --build

down:
	docker compose -f docker-compose.dev.yml down

test:
	$(PY) -m pytest -q

eval:
	$(PY) -m services.evaluation.app.runner

lint:
	$(VENV)/bin/ruff check apps packages services scripts tests
