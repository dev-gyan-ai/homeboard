.DEFAULT_GOAL := help

.PHONY: help hooks hooks-run hooks-selftest secrets-scan build up down reset logs smoke lock-api lock-web migrate migration test lint lint-api lint-web fmt test-web gen-api check-api seed e2e

help:
	@echo Targets - the README Commands table lists the plain command for each:
	@echo   make help            This list
	@echo   make hooks           Enable git hooks and build the hook runner image
	@echo   make hooks-run       Run all hooks against the whole repo
	@echo   make hooks-selftest  Prove the hook and tooling setup works
	@echo   make secrets-scan    Scan the full git history for secrets
	@echo   make build           Build all images
	@echo   make up              Start the stack
	@echo   make down            Stop the stack
	@echo   make reset           Stop the stack and delete its data
	@echo   make logs            Follow the stack logs
	@echo   make smoke           Run the stack smoke check
	@echo   make lock-api        Refresh backend/uv.lock
	@echo   make lock-web        Refresh frontend/package-lock.json
	@echo   make migrate         Apply database migrations
	@echo   make migration       Create a migration: make migration m="message"
	@echo   make test            Run backend tests
	@echo   make lint            Lint backend and frontend - from S0-004 and S0-005
	@echo   make lint-api        Ruff and mypy
	@echo   make lint-web        ESLint, typecheck, Prettier check - from S0-005
	@echo   make fmt             Format backend (frontend from S0-005)
	@echo   make test-web        Run frontend tests - from S0-005
	@echo   make gen-api         Regenerate the API client - from S0-005
	@echo   make check-api       Check the API client is current - from S0-005
	@echo   make seed            Load demo data - from S0-009
	@echo   make e2e             Run Playwright end-to-end tests - from S0-010

hooks:
	git config core.hooksPath tools/git-hooks
	docker compose build tools

hooks-run:
	docker compose run --rm tools pre-commit run --all-files

hooks-selftest:
	docker compose run --rm tools sh tools/hooks/selftest.sh

secrets-scan:
	docker compose run --rm tools gitleaks git --redact --config .gitleaks.toml

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

reset:
	docker compose down -v --remove-orphans

logs:
	docker compose logs -f --tail=200

smoke:
	docker compose run --rm --no-deps api python -m devtools.smoke

lock-api:
	docker compose run --rm tools sh -c "cd backend && uv lock"

lock-web:
	docker compose run --rm tools sh -c "cd frontend && npm install --package-lock-only"

migrate:
	docker compose run --rm api alembic upgrade head

migration:
	docker compose run --rm api alembic revision --autogenerate -m "$(m)"

test:
	docker compose run --rm api pytest

lint:
	$(error lint is not available yet: it arrives with S0-004 and S0-005)

lint-api:
	docker compose run --rm api ruff check .
	docker compose run --rm api ruff format --check .
	docker compose run --rm api mypy app

lint-web:
	$(error lint-web is not available yet: it arrives with S0-005)

fmt:
	docker compose run --rm api ruff check . --fix
	docker compose run --rm api ruff format .
	@echo Frontend formatting arrives with S0-005

test-web:
	$(error test-web is not available yet: it arrives with S0-005)

gen-api:
	$(error gen-api is not available yet: it arrives with S0-005)

check-api:
	$(error check-api is not available yet: it arrives with S0-005)

seed:
	$(error seed is not available yet: it arrives with S0-009)

e2e:
	$(error e2e is not available yet: it arrives with S0-010)
