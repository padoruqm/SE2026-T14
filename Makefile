.DEFAULT_GOAL := help
.PHONY: help dev test lint

PYTHON ?= python3
BACKEND_ENV = PYTHONPATH=backend

help:
	@printf '%s\n' 'Available targets: dev, test, lint'
	@printf '%s\n' 'dev: run the FastAPI backend on http://127.0.0.1:8000'
	@printf '%s\n' 'test: run backend unit/API tests'
	@printf '%s\n' 'lint: run Ruff lint and formatting checks, then check whitespace'

dev:
	$(BACKEND_ENV) $(PYTHON) -m uvicorn app.main:app --reload

test:
	$(BACKEND_ENV) $(PYTHON) -m unittest discover -s backend/tests -v

lint:
	cd backend && ruff check . && ruff format --check .
	git diff --check
