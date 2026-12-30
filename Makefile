# Each line is one command that works in cmd and in sh. Plain commands are in README.md.

.DEFAULT_GOAL := help
.PHONY: help install start stop start-backend stop-backend start-frontend stop-frontend \
	dev-backend dev-frontend \
	test-unit test-unit-cov test-integration test-integration-cov test-ui test-ui-cov test-ui-e2e \
	pre-commit lint-ui api-schema

help:
	$(info install                 install dependencies, git hooks and the test browser)
	$(info start                   build and start both containers)
	$(info stop                    stop both containers, the data stays)
	$(info start-backend           build and start the backend container)
	$(info stop-backend            stop the backend container)
	$(info start-frontend          build and start the frontend container)
	$(info stop-frontend           stop the frontend container)
	$(info dev-backend             run the backend locally with reload)
	$(info dev-frontend            run the frontend locally with reload)
	$(info test-unit               backend unit tests)
	$(info test-unit-cov           backend unit tests with coverage)
	$(info test-integration        backend integration tests)
	$(info test-integration-cov    backend integration tests with coverage)
	$(info test-ui                 frontend unit tests)
	$(info test-ui-cov             frontend unit tests with coverage)
	$(info test-ui-e2e             end-to-end tests in a browser)
	$(info pre-commit              all pre-commit checks)
	$(info lint-ui                 frontend lint and type check)
	$(info api-schema              regenerate the API schema)
	@cd .

install:
	uv sync
	uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
	npm --prefix frontend ci
	npm --prefix frontend run e2e:install

start:
	docker compose up -d --build --wait

stop:
	docker compose down

start-backend:
	docker compose up -d --build --wait backend

stop-backend:
	docker compose stop backend

start-frontend:
	docker compose up -d --build --wait --no-deps frontend

stop-frontend:
	docker compose stop frontend

dev-backend:
	uv run uvicorn llm_resume_screening.api.app:create_app --factory --reload --reload-dir src --port 8000

dev-frontend:
	npm --prefix frontend run dev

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

api-schema:
	uv run python scripts/export_openapi.py openapi.json
