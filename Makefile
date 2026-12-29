# Each line is one command that works in cmd and in sh. Plain commands are in README.md.
SERVICES = uv run python scripts/services.py

.DEFAULT_GOAL := help
.PHONY: help install start stop status start-backend stop-backend start-frontend stop-frontend \
	test-unit test-unit-cov test-integration test-integration-cov test-ui test-ui-cov test-ui-e2e \
	pre-commit lint-ui api-types

help:
	$(info install                 install dependencies, git hooks and the test browser)
	$(info start, stop, status     both services in the background)
	$(info start-backend           start only the backend)
	$(info stop-backend            stop only the backend)
	$(info start-frontend          start only the frontend)
	$(info stop-frontend           stop only the frontend)
	$(info test-unit               backend unit tests)
	$(info test-unit-cov           backend unit tests with coverage)
	$(info test-integration        backend integration tests)
	$(info test-integration-cov    backend integration tests with coverage)
	$(info test-ui                 frontend unit tests)
	$(info test-ui-cov             frontend unit tests with coverage)
	$(info test-ui-e2e             end-to-end tests in a browser)
	$(info pre-commit              all pre-commit checks)
	$(info lint-ui                 frontend lint and type check)
	$(info api-types               regenerate the frontend API types)
	@cd .

install:
	uv sync
	uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
	npm --prefix frontend ci
	npm --prefix frontend run e2e:install

start stop status:
	$(SERVICES) $@

start-backend:
	$(SERVICES) start backend

stop-backend:
	$(SERVICES) stop backend

start-frontend:
	$(SERVICES) start frontend

stop-frontend:
	$(SERVICES) stop frontend

test-unit:
	uv run pytest -m unit

test-unit-cov:
	uv run pytest -m unit --cov

test-integration:
	uv run pytest -m integration

test-integration-cov:
	uv run pytest -m integration --cov

test-ui:
	npm --prefix frontend run test:unit

test-ui-cov:
	npm --prefix frontend run test

test-ui-e2e:
	npm --prefix frontend run e2e

pre-commit:
	uv run pre-commit run --all-files

lint-ui:
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

api-types:
	npm --prefix frontend run api:types
