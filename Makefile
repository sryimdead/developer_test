.PHONY: dev test lint migrate install

VENV ?= .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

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
	@set -e; \
	PYTHON_BIN=""; \
	for candidate in python3.13 python3.12 python3; do \
		if command -v "$$candidate" >/dev/null 2>&1 \
			&& "$$candidate" -c 'import sys; exit(0 if (3, 12) <= sys.version_info[:2] < (3, 14) else 1)' 2>/dev/null; then \
			PYTHON_BIN="$$candidate"; \
			break; \
		fi; \
	done; \
	if [ -z "$$PYTHON_BIN" ]; then \
		echo "Ошибка: не найден Python 3.12 или 3.13 в PATH."; \
		echo "Установите интерпретатор, например:"; \
		echo "  sudo apt install python3.12 python3.12-venv"; \
		echo "или:"; \
		echo "  sudo apt install python3.13 python3.13-venv"; \
		exit 1; \
	fi; \
	echo "Используется $$("$$PYTHON_BIN" --version) ($$(command -v "$$PYTHON_BIN"))"; \
	"$$PYTHON_BIN" -m venv $(VENV); \
	$(PIP) install --upgrade pip; \
	$(PIP) install -r requirements.txt
