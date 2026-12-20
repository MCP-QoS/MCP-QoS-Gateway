#!/usr/bin/env bash
# E14 — bursty background load (M8). Brings up the stack (local PG pool=4, reference server,
# proxy) and runs the burst workload under baseline (QoS off) and qpc, so we can contrast the
# interactive tail during a background burst with and without adaptive QoS.
#
#   bash scripts/run_e14.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD" PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"
PY=.venv/bin/python
PROXY_PORT="${PROXY_PORT:-8010}"
TARGET="http://127.0.0.1:$PROXY_PORT/mcp"
POOL="${POOL:-4}"
I="${I:-6}"; BATCH="${BATCH:-10}"; BURST_BG="${BURST_BG:-40}"
DURATION="${DURATION:-40}"; BURST_START="${BURST_START:-15}"; BURST_DUR="${BURST_DUR:-12}"

cleanup() { kill "${PROXY:-}" "${SRV:-}" "${API:-}" "${CTRL:-}" 2>/dev/null || true; make pg-local-down >/dev/null 2>&1 || true; }
trap cleanup EXIT
pkill -f "dataplane.proxy" 2>/dev/null || true

make pg-local >/dev/null 2>&1
echo "local postgres up on :5433 (pool=$POOL)"
API_CONCURRENCY=8 $PY -m uvicorn backends.api_stub.server:app --host 127.0.0.1 --port 8002 >/tmp/e14_api.log 2>&1 &
API=$!

start_stack() {  # fresh server + proxy
  kill "${SRV:-}" "${PROXY:-}" 2>/dev/null || true; sleep 0.5
  $PGBIN/psql -q -h 127.0.0.1 -p 5433 -d mcpqos -c "TRUNCATE events;" 2>/dev/null || true
  DATABASE_URL="postgresql://$USER@127.0.0.1:5433/mcpqos" PG_POOL_MAX="$POOL" \
      DB_COMPLEX_FACTOR="${DB_COMPLEX_FACTOR:-8}" API_STUB_URL=http://127.0.0.1:8002/call \
      $PY -m uvicorn mcp_servers.reference_server:app --host 127.0.0.1 --port 8001 >/tmp/e14_srv.log 2>&1 &
  SRV=$!
  for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 && break; sleep 0.3; done
  QOS_ENABLED=0 MCP_TRACE_PATH="results/e14/trace_e14_$1.jsonl" \
      $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" >/tmp/e14_proxy.log 2>&1 &
  PROXY=$!
  for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && break; sleep 0.3; done
}

for policy in baseline qpc; do
  echo ""; echo "=================== E14 burst  policy=$policy ==================="
  start_stack "$policy"
  CTRL=""
  if [ "$policy" = "baseline" ]; then
    curl -s -X POST "http://127.0.0.1:$PROXY_PORT/control/config" -H 'content-type: application/json' \
        -d '{"qos_enabled":false}' >/dev/null || true
  else
    curl -s -X POST "http://127.0.0.1:$PROXY_PORT/control/config" -H 'content-type: application/json' \
        -d '{"qos_enabled":true,"weights":{"interactive":8,"batch":5,"background":1},"caps":{"postgres":8,"external_api":8}}' >/dev/null || true
    $PY -m control.qpc_controller --proxy "http://127.0.0.1:$PROXY_PORT" --interval 1.0 --dwell 4 \
        --log results/e14/qpc_log_e14.jsonl --no-warm-start &
    CTRL=$!
  fi
  $PY -m experiments.e14_burst --policy "$policy" --target "$TARGET" \
      --interactive "$I" --batch "$BATCH" --burst-bg "$BURST_BG" \
      --duration "$DURATION" --burst-start "$BURST_START" --burst-dur "$BURST_DUR"
  [ -n "$CTRL" ] && kill "$CTRL" 2>/dev/null || true
  sleep 2
done
echo ""; echo "E14 done — results/e14/e14_burst_{baseline,qpc}.json"
