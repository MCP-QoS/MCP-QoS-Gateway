#!/usr/bin/env bash
# Waits for the running e7 multi-rep to finish, then runs the remaining campaign:
# RQ7 blind-id reps (scripts/reps_e12.sh) and the M8 burst experiment (scripts/run_e14.sh).
# Launched in the background so the campaign completes without supervision.
set -uo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD" PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"

echo "[chain] waiting for e7 multi-rep to finish..."
while pgrep -f 'experiments.repeat --exp e7' >/dev/null; do sleep 10; done
echo "[chain] e7 done. aggregating e7..."
.venv/bin/python -m experiments.repeat --exp e7 --aggregate-only >/tmp/e7_agg.log 2>&1 || true

echo "[chain] starting RQ7 blind-id reps (e12 x ${REPS:-5})..."
REPS="${REPS:-5}" bash scripts/reps_e12.sh >/tmp/e12_reps.log 2>&1 || echo "[chain] e12 reps errored (continuing)"

echo "[chain] starting M8 burst experiment..."
bash scripts/run_e14.sh >/tmp/e14.log 2>&1 || echo "[chain] e14 errored (continuing)"

echo "[chain] campaign complete."
