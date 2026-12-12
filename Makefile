.DEFAULT_GOAL := help

.PHONY: help hooks hooks-run hooks-selftest secrets-scan build up down reset logs smoke lock-api lock-web migrate migration test lint lint-api lint-web fmt test-web gen-api check-api seed e2e

help:
	@echo Targets - the README Commands table lists the plain command for each:
	@echo   make help            This list
	@echo   make hooks           Enable git hooks and build the hook runner image
	@echo   make hooks-run       Run all hooks against the whole repo
	@echo   make hooks-selftest  Prove the hook and tooling setup works
	@echo   make secrets-scan    Scan the full git history for secrets
	@echo   make build           Build all images - from S0-003
	@echo   make up              Start the stack - from S0-003
	@echo   make down            Stop the stack - from S0-003
	@echo   make reset           Stop the stack and delete its data - from S0-003
	@echo   make logs            Follow the stack logs - from S0-003
	@echo   make smoke           Run the stack smoke check - from S0-003
	@echo   make lock-api        Refresh backend/uv.lock - from S0-003
	@echo   make lock-web        Refresh frontend/package-lock.json - from S0-003
	@echo   make migrate         Apply database migrations - from S0-004
	@echo   make migration       Create a migration with m=message - from S0-004
	@echo   make test            Run backend tests - from S0-004
	@echo   make lint            Lint backend and frontend - from S0-004 and S0-005
	@echo   make lint-api        Ruff and mypy - from S0-004
	@echo   make lint-web        ESLint, typecheck, Prettier check - from S0-005
	@echo   make fmt             Format backend and frontend - from S0-004 and S0-005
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
	$(error build is not available yet: it arrives with S0-003)

up:
	$(error up is not available yet: it arrives with S0-003)

down:
	$(error down is not available yet: it arrives with S0-003)

reset:
	$(error reset is not available yet: it arrives with S0-003)

logs:
	$(error logs is not available yet: it arrives with S0-003)

smoke:
	$(error smoke is not available yet: it arrives with S0-003)

lock-api:
	$(error lock-api is not available yet: it arrives with S0-003)

lock-web:
	$(error lock-web is not available yet: it arrives with S0-003)

migrate:
	$(error migrate is not available yet: it arrives with S0-004)

migration:
	$(error migration is not available yet: it arrives with S0-004)

test:
	$(error test is not available yet: it arrives with S0-004)

lint:
	$(error lint is not available yet: it arrives with S0-004 and S0-005)

lint-api:
	$(error lint-api is not available yet: it arrives with S0-004)

lint-web:
	$(error lint-web is not available yet: it arrives with S0-005)

fmt:
	$(error fmt is not available yet: it arrives with S0-004 and S0-005)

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
