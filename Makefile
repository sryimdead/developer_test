.PHONY: dev test lint migrate install

VENV ?= .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
REQUIRED_PYTHON := 3.12

dev:
	cp -n .env.example .env 2>/dev/null || true
	docker compose up --build

test:
	$(PYTHON) -m pytest -v

lint:
	$(PYTHON) -m ruff check app tests alembic
	$(PYTHON) -m ruff format --check app tests alembic

migrate:
	$(PYTHON) -m alembic upgrade head

install:
	@python3 -c "import sys; v=sys.version_info; exit(0 if (3,12) <= v[:2] < (3,14) else 1)" \
		|| (echo "Требуется Python $(REQUIRED_PYTHON) или 3.13. Установлен: $$(python3 --version)"; exit 1)
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
