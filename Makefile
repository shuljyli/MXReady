# MXReady 开发命令入口（Linux / macOS）
# 用法: make install | dev | test | lint | format | typecheck | build | release | frontend | clean
PYTHON ?= python3
VENV := .venv
PIP := $(VENV)/bin/pip
PYTEST := $(VENV)/bin/python -m pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

.PHONY: install dev test lint format typecheck contracts build release frontend clean

install:
	$(PYTHON) -m venv $(VENV)
	$(PIP) install -e ".[dev]"
	cd frontend && npm ci

dev:
	$(VENV)/bin/uvicorn mxready.app:create_app --factory --reload --port 8000

test:
	$(PYTEST) --cov=mxready --cov=mxready_runner --cov-report=term-missing --cov-fail-under=80

lint:
	$(RUFF) check src scripts tests packaging mcp/src mcp/tests
	$(RUFF) format --check src scripts tests packaging mcp/src mcp/tests

format:
	$(RUFF) format src scripts tests packaging mcp/src mcp/tests

typecheck:
	$(MYPY)
	$(MYPY) --platform win32

contracts:
	$(VENV)/bin/python scripts/generate_contracts.py

build:
	cd frontend && npm run build

release:
	$(VENV)/bin/python scripts/build_release.py

frontend:
	cd frontend && npm run dev

clean:
	rm -rf .pytest-temp
