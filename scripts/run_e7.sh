#!/usr/bin/env bash
# Phase 4 / Gate G4: QPC controller vs static placements (E7, figure F6).
#
# Two regimes that differ ONLY in the backend's real concurrency (PG_POOL_MAX):
#   cliff     pool=8  — the Phase-2 static config (caps postgres at 8) is well matched
#   mismatch  pool=1  — the same static config over-admits 8 into a single-connection
#                       pool (think: DBA dropped the connection limit), so the queueing
#                       migrates INSIDE the backend where tiers mix FIFO and WFQ can no
#                       longer protect interactive; the controller has to discover the
#                       effective capacity online and pull the cap down.
# For each regime runs: baseline (QoS off), static8, static4, qpc — then the G4 report.
# Load is sustained (duration-based, closed-loop); the warmup window is dropped for
# every policy alike.
#
#   bash scripts/run_e7.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python

REGIMES="${REGIMES:-cliff:8 mismatch:1}"
POLICIES="${POLICIES:-baseline static8 static4 adaptive qpc}"
I="${I:-8}"; B="${B:-28}"; BG="${BG:-28}"
DURATION="${DURATION:-25}"; WARMUP="${WARMUP:-18}"
# Dedicated ports: the default 8000 is a popular dev port and a foreign server already
# listening there will silently absorb the workload (observed: an unrelated app 404'd
# every call and no policy saw any contention). The health check below also verifies
# the responder is OUR proxy, not whoever else got the port first.
PROXY_PORT="${PROXY_PORT:-8010}"
TARGET="http://127.0.0.1:$PROXY_PORT/mcp"

cleanup() {
  kill "${PROXY:-}" "${SRV:-}" "${API:-}" 2>/dev/null || true
  make pg-local-down >/dev/null 2>&1 || true
}
trap cleanup EXIT

make pg-local >/dev/null 2>&1
echo "local postgres up on :5433"
API_CONCURRENCY=8 $PY -m uvicorn backends.api_stub.server:app --host 127.0.0.1 --port 8002 \
    >/tmp/mcpqos_api.log 2>&1 &
API=$!

start_server() {  # $1 = pool size; fresh asyncpg pool + truncated write table per call
  kill "${SRV:-}" 2>/dev/null || true; sleep 0.5
  $PGBIN/psql -q -h 127.0.0.1 -p 5433 -d mcpqos -c "TRUNCATE events;" 2>/dev/null || true
  # DB_COMPLEX_FACTOR=8 -> complex query ~40ms on 2026 hardware (matches the Phase-1/2
  # calibration; without it PG18 parallel scans finish in ~5ms and the pool can never
  # saturate before the proxy event loop does).
  DATABASE_URL="postgresql://$USER@127.0.0.1:5433/mcpqos" PG_POOL_MAX="$1" \
      DB_COMPLEX_FACTOR="${DB_COMPLEX_FACTOR:-8}" \
      API_STUB_URL=http://127.0.0.1:8002/call \
      $PY -m uvicorn mcp_servers.reference_server:app --host 127.0.0.1 --port 8001 \
      >/tmp/mcpqos_srv.log 2>&1 &
  SRV=$!
  for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 && break; sleep 0.3; done
  curl -s http://127.0.0.1:8001/healthz | grep -q '"postgres":true' \
      || { echo "ABORT: Postgres not connected"; tail -4 /tmp/mcpqos_srv.log; exit 1; }
}

PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"
for spec in $REGIMES; do
  regime="${spec%%:*}"; pool="${spec##*:}"
  echo ""
  echo "=================== regime=$regime  (PG_POOL_MAX=$pool) ==================="

  for policy in $POLICIES; do
    # Fresh server + proxy per policy so no policy is measured on backends degraded by an
    # earlier one (fixed-order confound: the last policy otherwise inherits accumulated
    # write bloat and warmed/cooled state, which inflated variance between runs).
    start_server "$pool"
    kill "${PROXY:-}" 2>/dev/null || true; sleep 0.5
    QOS_ENABLED=0 MCP_TRACE_PATH="results/e07/trace_e7_${regime}_${policy}.jsonl" \
        $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" \
        >/tmp/mcpqos_proxy.log 2>&1 &
    PROXY=$!
    for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && break; sleep 0.3; done
    curl -s "http://127.0.0.1:$PROXY_PORT/healthz" | grep -q '"qos_enabled"' \
        || { echo "ABORT: port $PROXY_PORT is answering but is not the mcp-qos proxy"; exit 1; }

    $PY -m experiments.e7_qpc_vs_static --regime "$regime" --policy "$policy" --pool "$pool" \
        --interactive "$I" --batch "$B" --background "$BG" \
        --duration "$DURATION" --warmup "$WARMUP" --target "$TARGET"
    sleep 2   # let queues fully drain before tearing down
  done
done

$PY -m experiments.e7_qpc_vs_static --report
