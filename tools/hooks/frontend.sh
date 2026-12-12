#!/bin/sh
# Runs eslint/prettier from frontend's own lockfile. Usage: frontend.sh <eslint|prettier> [files...]
if [ ! -f frontend/package-lock.json ]; then
  echo "skip: frontend not initialised"
  exit 0
fi
mode="$1"
shift
set -e
want=$(sha256sum frontend/package-lock.json | cut -d' ' -f1)
have=$(cat frontend/node_modules/.lock-sha 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  npm ci --prefix frontend
  echo "$want" > frontend/node_modules/.lock-sha
fi
# strip the frontend/ prefix from file arguments, then run from frontend/
for f in "$@"; do
  shift
  set -- "$@" "${f#frontend/}"
done
cd frontend
case "$mode" in
  eslint) exec npx --no-install eslint --max-warnings=0 --fix "$@" ;;
  prettier) exec npx --no-install prettier --write --ignore-unknown "$@" ;;
  *) echo "frontend.sh: unknown mode $mode" >&2; exit 2 ;;
esac
