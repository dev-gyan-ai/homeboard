#!/bin/sh
# Runs ruff/mypy from backend's own lockfile. Usage: backend.sh <ruff-check|ruff-format|mypy> [files...]
if [ ! -f backend/pyproject.toml ]; then
  echo "skip: backend not initialised"
  exit 0
fi
mode="$1"
shift
set -e
uv sync --project backend --frozen --quiet
case "$mode" in
  ruff-check) exec uv run --project backend --frozen --no-sync ruff check --fix --force-exclude "$@" ;;
  ruff-format) exec uv run --project backend --frozen --no-sync ruff format --force-exclude "$@" ;;
  mypy) cd backend && exec uv run --frozen --no-sync mypy app ;;
  *) echo "backend.sh: unknown mode $mode" >&2; exit 2 ;;
esac
