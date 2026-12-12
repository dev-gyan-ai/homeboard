#!/bin/sh
# Keep the e2e-node-modules volume in step with package-lock.json, then run Playwright.
# No arguments or only options (e.g. `--project=desktop-chromium`): `npx playwright test <args>`,
# so `make e2e ARGS=...` appends to the test command. Anything else runs as a command (e.g. `sh`).
# Run by `sh` (copied into the image), so it needs no executable bit on Windows checkouts.
set -e
cd /e2e
want=$(sha256sum package-lock.json | cut -d' ' -f1)
have=$(cat node_modules/.lock-sha 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  echo "package-lock.json changed since node_modules was built: running npm ci"
  npm ci
  echo "$want" > node_modules/.lock-sha
fi
case "${1:-}" in
  "" | -*) exec npx --no-install playwright test "$@" ;;
  *) exec "$@" ;;
esac
