#!/usr/bin/env bash
# E12 — blind backend-capacity identification on REAL MCP servers (extends E11).
#
# Stands up: local Postgres (:5433) -> the stdio<->HTTP MCP bridge (:8020, spawning the
# official filesystem + postgres MCP servers) -> the MCP-QoS proxy (:8010). Then:
#   1. runs the QPC BLIND (budget=32; the real postgres MCP server's node-pg pool, default
#      max=10, is never configured or disclosed) -> results/e11/qpc_log_e11.jsonl
#   2. runs a fine-grained admission-cap sweep to measure the ground-truth knee X(cap)
#      -> results/e12/e12_knee.csv
#   3. generates F11 and prints the verdict (swept knee vs the probe's blind capacity_est).
#
#   bash scripts/run_e12.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python

PROXY_PORT="${PROXY_PORT:-8010}"
BRIDGE_PORT="${BRIDGE_PORT:-8020}"
TARGET="http://127.0.0.1:$PROXY_PORT/mcp"
FS_DIR="${MCP_BRIDGE_FS_DIR:-/tmp/mcp_qos_fs}"
PG_URL="postgresql://$USER@127.0.0.1:5433/mcpqos"
I="${I:-8}"; B="${B:-60}"; BG="${BG:-8}"
DURATION="${DURATION:-30}"; WARMUP="${WARMUP:-10}"; HEAVY="${HEAVY:-0.1}"

cleanup() {
  kill "${PROXY:-}" "${BRIDGE:-}" 2>/dev/null || true
  make pg-local-down >/dev/null 2>&1 || true
}
trap cleanup EXIT
pkill -f "backends.mcp_bridge.server" 2>/dev/null || true
pkill -f "dataplane.proxy" 2>/dev/null || true

# 1. real Postgres + fs sandbox
make pg-local >/dev/null 2>&1
echo "local postgres up on :5433"
mkdir -p "$FS_DIR"; for i in 0 1 2 3 4; do echo "e12 file $i" > "$FS_DIR/f$i.txt"; done

# 2. real MCP servers behind the bridge
npx -y @modelcontextprotocol/server-filesystem --help >/dev/null 2>&1 || true
npx -y @modelcontextprotocol/server-postgres --help  >/dev/null 2>&1 || true
MCP_BRIDGE_FS_DIR="$FS_DIR" MCP_BRIDGE_PG_URL="$PG_URL" \
    $PY -m uvicorn backends.mcp_bridge.server:app --host 127.0.0.1 --port "$BRIDGE_PORT" \
    >/tmp/mcpqos_bridge.log 2>&1 &
BRIDGE=$!
for _ in $(seq 1 40); do
  curl -s "http://127.0.0.1:$BRIDGE_PORT/healthz" | grep -qE '"ready": *true' && break; sleep 0.5
done
curl -s "http://127.0.0.1:$BRIDGE_PORT/healthz" | grep -qE '"ready": *true' \
    || { echo "ABORT: bridge/real MCP servers not ready"; tail -5 /tmp/mcpqos_bridge.log; exit 1; }
echo "bridge up on :$BRIDGE_PORT (real filesystem + postgres MCP servers)"

# 3. MCP-QoS proxy -> bridge
QOS_ENABLED=0 MCP_SERVER_URL="http://127.0.0.1:$BRIDGE_PORT/mcp" \
    $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" \
    >/tmp/mcpqos_proxy.log 2>&1 &
PROXY=$!
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && break; sleep 0.3; done
echo "proxy up on :$PROXY_PORT -> bridge"
export MCP_BRIDGE_FS_DIR="$FS_DIR"

# 4. blind QPC pass (writes results/e11/qpc_log_e11.jsonl)
echo ""; echo "=================== 1/3  QPC blind (budget=32) ==================="
$PY -m experiments.e11_real_mcp --policy qpc --target "$TARGET" \
    --interactive "$I" --batch "$B" --background "$BG" \
    --duration "$DURATION" --warmup "$WARMUP" --heavy-sec "$HEAVY" --fs-dir "$FS_DIR"

# reset the proxy to a clean, wide-open state before the independent sweep
curl -s -X POST "http://127.0.0.1:$PROXY_PORT/control/config" -H 'content-type: application/json' \
    -d '{"qos_enabled":true,"caps":{"postgres":32}}' >/dev/null || true
sleep 2

# 5. fine-grained ground-truth knee sweep
echo ""; echo "=================== 2/3  ground-truth knee sweep ==================="
$PY -m experiments.e12_blind_id --sweep --target "$TARGET"

# 6. figure + verdict
echo ""; echo "=================== 3/3  figure + verdict ==================="
$PY -m analysis.figures --only f11_blind_id || true
$PY -m experiments.e12_blind_id --report
