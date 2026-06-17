.PHONY: dev test lint migrate

VENV ?= .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

dev:
	cp -n .env.example .env 2>/dev/null || true
	docker compose up --build

test:
	$(PYTHON) -m pytest -v

lint:
	$(PYTHON) -m ruff check app tests
	$(PYTHON) -m ruff format --check app tests

migrate:
	$(PYTHON) -m alembic upgrade head

install:
	python3 -m venv $(VENV)
	$(PIP) install -r requirements.txt
