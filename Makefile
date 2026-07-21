.PHONY: setup format lint typecheck test test-unit test-integration test-e2e test-security test-performance coverage config-validate compose-up compose-down migrate seed demo eval docs docker-build terraform-validate verify

setup:
	uv sync --extra dev
	cd ui && npm ci

format:
	uv run ruff format .
	uv run ruff check --fix .
	cd ui && npm run format

lint:
	uv run ruff check .
	uv run ruff format --check .
	cd ui && npm run lint

typecheck:
	uv run mypy src/agent_platform
	cd ui && npm run typecheck

test:
	uv run pytest tests/unit tests/contract

test-unit:
	uv run pytest tests/unit

test-integration:
	uv run pytest -m integration

test-e2e:
	uv run pytest -m e2e

test-security:
	uv run pytest -m security

test-performance:
	docker compose stop worker
	docker compose --profile performance run --rm -e PHASE=latency k6; status=$$?; docker compose start worker; test $$status -eq 0
	docker compose --profile performance run --rm -e PHASE=throughput k6

coverage:
	uv run pytest --cov=agent_platform --cov-report=term-missing --cov-report=html

config-validate:
	uv run agent-platform config validate --json

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

migrate:
	uv run alembic upgrade head

seed:
	uv run agent-platform demo seed --json

demo:
	uv run agent-platform demo run --json

eval:
	uv run python scripts/run_evaluations.py

docs:
	uv run mkdocs build --strict

docker-build:
	docker build -t enterprise-agent-platform:local .

terraform-validate:
	terraform -chdir=infrastructure/terraform/environments/dev init -backend=false
	terraform -chdir=infrastructure/terraform/environments/dev validate

verify: lint typecheck test test-security config-validate
	uv run python scripts/verify_repo.py
	cd ui && npm run build
