#!/usr/bin/env bash
# Phase 6 / Gate G6: adaptation under a mid-run capacity shift (E9, figure F7).
#
# All traffic is slow_api -> the runtime-resizable API stub (no Postgres needed). Runs the
# STATIC policy (config frozen at the phase-1 optimum) then the QPC controller, each across
# a capacity shift (external_api concurrency c_hi -> c_lo injected mid-run), then the G6
# report. Gate G6: QPC holds the interactive SLO in phase 2 where static drops it.
#
# Each policy gets a FRESH stub + server + proxy (deterministic; no cross-policy state).
#
#   bash scripts/run_e9.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python

PROXY_PORT="${PROXY_PORT:-8010}"
TARGET="http://127.0.0.1:$PROXY_PORT/mcp"
STUB="http://127.0.0.1:8002"
C_HI="${C_HI:-8}"; C_LO="${C_LO:-2}"
I="${I:-4}"; BG="${BG:-24}"
POLICIES="${POLICIES:-static qpc}"

API=""; SRV=""; PROXY=""
cleanup() { kill "$PROXY" "$SRV" "$API" 2>/dev/null || true; }
trap cleanup EXIT

start_stack() {  # fresh stub (at C_HI) + server + proxy
  kill "$PROXY" "$SRV" "$API" 2>/dev/null || true; sleep 0.5
  API_CONCURRENCY="$C_HI" API_QUEUE_MAX=512 $PY -m uvicorn backends.api_stub.server:app \
      --host 127.0.0.1 --port 8002 >/tmp/mcpqos_api.log 2>&1 &
  API=$!
  API_STUB_URL=http://127.0.0.1:8002/call $PY -m uvicorn mcp_servers.reference_server:app \
      --host 127.0.0.1 --port 8001 >/tmp/mcpqos_srv.log 2>&1 &
  SRV=$!
  QOS_ENABLED=1 MCP_TRACE_PATH="results/e09/trace_e9_$1.jsonl" \
      $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" \
      >/tmp/mcpqos_proxy.log 2>&1 &
  PROXY=$!
  for _ in $(seq 1 50); do
    curl -sf http://127.0.0.1:8002/healthz >/dev/null 2>&1 \
      && curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 \
      && curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && return 0
    sleep 0.3
  done
  echo "ABORT: stack did not come up for policy $1"; exit 1
}

for policy in $POLICIES; do
  start_stack "$policy"
  $PY -m experiments.e9_shift --policy "$policy" --target "$TARGET" --stub "$STUB" \
      --interactive "$I" --background "$BG" --c-hi "$C_HI" --c-lo "$C_LO"
  sleep 2
done

$PY -m experiments.e9_shift --report
