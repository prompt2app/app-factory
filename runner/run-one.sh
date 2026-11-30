#!/usr/bin/env bash
# Host side (systemd p2a-runner@<n>): one fresh container per job, caches shared on the host.
set -euo pipefail
n="$1"; base=/srv/p2a
exec docker run --rm --name "p2a-runner-$n" \
  --cpus 4 --memory 7g --pids-limit 4096 --security-opt no-new-privileges \
  -v "$base/runners/$n:/creds:ro" \
  -v "$base/cache/target-$n:/cache/target" \
  -v "$base/cache/npm:/cache/npm" -v "$base/cache/pnpm:/cache/pnpm" \
  -v "$base/cache/cargo-registry:/home/runner/.cargo/registry" \
  p2a-runner:latest
