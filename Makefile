.PHONY: setup backend frontend check test lint scout

PYTHON ?= python3
VENV ?= backend/.venv
VENV_BIN := $(VENV)/bin

setup:
	$(PYTHON) -m venv $(VENV)
	$(VENV_BIN)/pip install --upgrade pip
	$(VENV_BIN)/pip install -r backend/requirements-dev.txt
	npm ci

backend:
	cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

frontend:
	npm run dev

scout:
	cd backend && .venv/bin/python -m app.job_scout run --config ../examples/workflow/scout_config.json --out ../.local/scout

lint:
	npm run lint
	cd backend && .venv/bin/ruff check app tests

test:
	npm run typecheck
	npm test
	cd backend && .venv/bin/python -m pytest

check: lint test
