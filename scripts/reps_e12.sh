#!/usr/bin/env bash
# Multi-run wrapper for RQ7 (blind capacity identification on a REAL MCP server).
# Runs scripts/run_e12.sh N times, snapshotting the blind-id meta + the QPC real-server
# result after each rep so experiments.agg_rq7 can aggregate across runs (mean +/- CI).
#
#   REPS=5 bash scripts/reps_e12.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD" PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"
REPS="${REPS:-5}"
DEST_ROOT="results/e12/reps"
mkdir -p "$DEST_ROOT"

for k in $(seq 0 $((REPS - 1))); do
  echo ""; echo "########## RQ7 blind-id rep $((k + 1))/$REPS ##########"
  bash scripts/run_e12.sh || { echo "rep $((k+1)) FAILED; continuing"; continue; }
  dest="$DEST_ROOT/rep$k"; mkdir -p "$dest"
  for f in results/e12/e12_blind_id.meta.json results/e12/e12_knee.csv \
           results/e11/e11_qpc.csv results/e11/e11_qpc.meta.json results/e11/qpc_log_e11.jsonl; do
    [ -f "$f" ] && cp -f "$f" "$dest/" || true
  done
  echo "snapshotted rep $k -> $dest"
done

.venv/bin/python -m experiments.agg_rq7 --root "$DEST_ROOT" --out results/tables/reps_rq7.md
