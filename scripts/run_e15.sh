#!/usr/bin/env bash
# E15: blind capacity identification on a RATE-LIMITED API backend (generality of C-A).
#
# The api_stub is given a HIDDEN concurrency C (E15_GROUND_TRUTH, default 6) that is NEVER
# disclosed to the controller. All traffic is slow_api -> the stub. For each rep: bring up a
# fresh stack, run the QPC blind pass (it descends the external_api cap from budget 32 and
# settles), then a fine-grained ground-truth knee sweep. Aggregate across reps.
#
#   REPS=5 E15_GROUND_TRUTH=6 bash scripts/run_e15.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python

PROXY_PORT="${PROXY_PORT:-8010}"
TARGET="http://127.0.0.1:$PROXY_PORT/mcp"
C="${E15_GROUND_TRUTH:-6}"; export E15_GROUND_TRUTH="$C"
REPS="${REPS:-5}"
DEST="results/e15/reps"; mkdir -p "$DEST"

API=""; SRV=""; PROXY=""
cleanup() { kill "$PROXY" "$SRV" "$API" 2>/dev/null || true; }
trap cleanup EXIT

start_stack() {  # fresh stub at the HIDDEN concurrency C + server + proxy
  kill "$PROXY" "$SRV" "$API" 2>/dev/null || true; sleep 0.5
  API_CONCURRENCY="$C" API_QUEUE_MAX=512 $PY -m uvicorn backends.api_stub.server:app \
      --host 127.0.0.1 --port 8002 >/tmp/mcpqos_api.log 2>&1 &
  API=$!
  API_STUB_URL=http://127.0.0.1:8002/call $PY -m uvicorn mcp_servers.reference_server:app \
      --host 127.0.0.1 --port 8001 >/tmp/mcpqos_srv.log 2>&1 &
  SRV=$!
  QOS_ENABLED=1 MCP_TRACE_PATH="results/e15/trace_e15.jsonl" \
      $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" \
      >/tmp/mcpqos_proxy.log 2>&1 &
  PROXY=$!
  for _ in $(seq 1 50); do
    curl -sf http://127.0.0.1:8002/healthz >/dev/null 2>&1 \
      && curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 \
      && curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && return 0
    sleep 0.3
  done
  echo "ABORT: stack did not come up"; exit 1
}

for k in $(seq 0 $((REPS - 1))); do
  echo ""; echo "########## E15 rep $((k + 1))/$REPS  (hidden C=$C) ##########"
  start_stack
  rm -f results/e15/qpc_log_e15.jsonl
  $PY -m experiments.e15_api_blind --blind --target "$TARGET" || { echo "blind FAILED"; continue; }
  $PY -m experiments.e15_api_blind --sweep --target "$TARGET" || echo "sweep FAILED (continuing)"
  $PY -m experiments.e15_api_blind --report
  d="$DEST/rep$k"; mkdir -p "$d"
  cp -f results/e15/e15_api_blind.meta.json results/e15/e15_knee.csv results/e15/qpc_log_e15.jsonl "$d/" 2>/dev/null || true
  sleep 2
done

$PY -m experiments.agg_e15 --root "$DEST" --out results/tables/reps_e15.md 2>/dev/null || \
  echo "(aggregator not present yet — run: python -m experiments.agg_e15)"
