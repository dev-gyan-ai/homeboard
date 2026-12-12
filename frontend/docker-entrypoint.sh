#!/bin/sh
# Keep the web-node-modules volume in step with package-lock.json, then run the command.
# Run by `sh` (the Dockerfile copies it to /usr/local/bin), so it also works from the
# bind mount and needs no executable bit on Windows checkouts.
set -e
cd /srv/frontend
want=$(sha256sum package-lock.json | cut -d' ' -f1)
have=$(cat node_modules/.lock-sha 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  echo "package-lock.json changed since node_modules was built: running npm ci"
  npm ci
  echo "$want" > node_modules/.lock-sha
fi
exec "$@"
