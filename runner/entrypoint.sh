#!/usr/bin/env bash
# Runs exactly one job in this (fresh) container, then exits; the host service starts a new container.
# /creds holds the runner registration (.runner, .credentials, .credentials_rsaparams), mounted read-only.
set -euo pipefail
cd /home/runner/actions-runner
cp /creds/.runner /creds/.credentials /creds/.credentials_rsaparams .
mkdir -p /cache/target /cache/npm /cache/pnpm /home/runner/.cargo/registry
./run.sh 2>&1 | while IFS= read -r line; do
  echo "$line"
  case "$line" in *"completed with result"*) sleep 2; pkill -INT -f Runner.Listener || true; break ;; esac
done
