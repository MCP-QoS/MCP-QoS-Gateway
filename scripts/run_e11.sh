#!/usr/bin/env bash
# E11 — MCP-QoS in front of REAL off-the-shelf MCP servers (external validity).
#
# Stands up: local Postgres (:5433) → the stdio↔HTTP MCP bridge (:8020, which spawns the
# official filesystem + postgres MCP servers) → the MCP-QoS proxy (:8010) pointed at the
# bridge. Then runs baseline / qos / qpc and prints the report. Everything is local and
# reproducible; no API keys, no live agent framework (the workload is the closed-loop
# multi-process generator issuing real tool calls).
#
#   bash scripts/run_e11.sh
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
DURATION="${DURATION:-20}"; WARMUP="${WARMUP:-10}"; HEAVY="${HEAVY:-0.1}"
POLICIES="${POLICIES:-baseline qos qpc}"

cleanup() {
  kill "${PROXY:-}" "${BRIDGE:-}" 2>/dev/null || true
  make pg-local-down >/dev/null 2>&1 || true
}
trap cleanup EXIT
pkill -f "backends.mcp_bridge.server" 2>/dev/null || true
pkill -f "dataplane.proxy" 2>/dev/null || true

# 1. real Postgres backend
make pg-local >/dev/null 2>&1
echo "local postgres up on :5433"

# 2. seed the filesystem-server sandbox with a few files the load reads
mkdir -p "$FS_DIR"
for i in 0 1 2 3 4; do echo "e11 file $i $(date)" > "$FS_DIR/f$i.txt"; done

# 3. prefetch the real MCP servers (first npx run downloads them), then start the bridge
echo "prefetching real MCP servers…"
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

# 4. the MCP-QoS proxy, forwarding to the bridge
QOS_ENABLED=0 MCP_SERVER_URL="http://127.0.0.1:$BRIDGE_PORT/mcp" \
    $PY -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port "$PROXY_PORT" \
    >/tmp/mcpqos_proxy.log 2>&1 &
PROXY=$!
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PROXY_PORT/healthz" >/dev/null 2>&1 && break; sleep 0.3; done
echo "proxy up on :$PROXY_PORT → bridge"

# 5. run each policy
export MCP_BRIDGE_FS_DIR="$FS_DIR"
for policy in $POLICIES; do
  echo ""; echo "=================== policy=$policy ==================="
  $PY -m experiments.e11_real_mcp --policy "$policy" --target "$TARGET" \
      --interactive "$I" --batch "$B" --background "$BG" \
      --duration "$DURATION" --warmup "$WARMUP" --heavy-sec "$HEAVY" --fs-dir "$FS_DIR"
  sleep 2
done

echo ""
$PY -m experiments.e11_real_mcp --report
