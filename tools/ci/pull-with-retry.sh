#!/bin/sh
# Pull images one at a time, retrying with exponential backoff and jitter.
# Anonymous registry pulls (ECR Public, Docker Hub, ghcr) are rate-limited per IP in short bursts,
# and CI runners share IPs, so a plain `docker pull` fails now and then with "toomanyrequests".
#
# Usage: tools/ci/pull-with-retry.sh IMAGE [IMAGE...]
# Env:   PULL_ATTEMPTS    attempts per image (default 6)
#        PULL_BASE_DELAY  seconds before the 2nd attempt, doubled each time (default 5: 5,10,20,40,80)
# Images already in the local daemon are skipped.
set -eu

attempts="${PULL_ATTEMPTS:-6}"
base_delay="${PULL_BASE_DELAY:-5}"

if [ "$#" -eq 0 ]; then
  echo "usage: $0 IMAGE [IMAGE...]" >&2
  exit 2
fi

# 0..($1-1), no bashisms.
rand() {
  awk -v n="$1" 'BEGIN { srand(); print int(rand() * n) }'
}

pull() {
  image="$1"
  if docker image inspect "$image" >/dev/null 2>&1; then
    echo "pull: $image already present"
    return 0
  fi
  n=1
  delay="$base_delay"
  while :; do
    echo "pull: $image (attempt $n/$attempts)"
    if docker pull --quiet "$image" >/dev/null; then
      return 0
    fi
    if [ "$n" -ge "$attempts" ]; then
      echo "pull: giving up on $image after $attempts attempts" >&2
      return 1
    fi
    wait_for=$((delay + $(rand $((delay / 2 + 1)))))
    echo "pull: failed, retrying in ${wait_for}s"
    sleep "$wait_for"
    n=$((n + 1))
    delay=$((delay * 2))
  done
}

for image in "$@"; do
  pull "$image"
done
