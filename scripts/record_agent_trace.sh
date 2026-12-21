#!/usr/bin/env bash
# Record real agent tool calls (local Ollama model, no API key) against the unmodified
# filesystem + postgres MCP servers. Uses its own temporary database; stops only what it starts.
#   OUT=results/e18/recordings/run1 REPS=3 bash scripts/record_agent_trace.sh
#   SUITE=heavy OUT=results/e18/recordings/heavy REPS=3 bash scripts/record_agent_trace.sh
#   SUITE=heavy ACTION=qos OUT=<new dir> REPLAY_ARGS="--light <run> --heavy <run>" bash ...   (E19)
#   SUITE=heavy ACTION=replay OUT=<new dir> REPLAY_ARGS="--light <run> --heavy <run>" bash ...
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY="${PY:-.venv/bin/python}"; PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"
OUT="${OUT:?set OUT to the output directory}"; SUITE="${SUITE:-light}"; ACTION="${ACTION:-record}"
PGPORT_=5434; BPORT=8021
for p in $PGPORT_ $BPORT; do
  if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null; then echo "ABORT: port $p in use"; exit 1; fi
done
[ "$ACTION" != record ] || curl -sf http://127.0.0.1:11434/api/version >/dev/null || { echo "ABORT: Ollama is not running"; exit 1; }
TMP="$(cd "$(mktemp -d)" && pwd -P)"; BRIDGE=""
cleanup() {
  [ -z "$BRIDGE" ] || { kill "$BRIDGE" 2>/dev/null || true; wait "$BRIDGE" 2>/dev/null || true; }
  "$PGBIN/pg_ctl" -D "$TMP/pg" stop -m fast >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT
"$PGBIN/initdb" -A trust -U owner -D "$TMP/pg" >/dev/null
"$PGBIN/pg_ctl" -w -D "$TMP/pg" -l "$TMP/pg.log" \
  -o "-p $PGPORT_ -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" start >/dev/null
PSQL=("$PGBIN/psql" -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -p "$PGPORT_" -U owner)
"${PSQL[@]}" -d postgres -c "CREATE DATABASE support"
"${PSQL[@]}" -d support -f experiments/agent_trace/seed.sql
[ "$SUITE" != heavy ] || "${PSQL[@]}" -d support -f experiments/agent_trace/seed_heavy.sql
mkdir "$TMP/files"
"$PY" -c "import sys, pathlib; from experiments.agent_trace.tasks import write_files; write_files(pathlib.Path(sys.argv[1]))" "$TMP/files"
MCP_BRIDGE_TIMING="$([ "$ACTION" = qos ] && echo 1 || echo 0)" \
  MCP_BRIDGE_FS_DIR="$TMP/files" MCP_BRIDGE_PG_URL="postgresql://agent_ro@127.0.0.1:$PGPORT_/support" \
  "$PY" -m uvicorn backends.mcp_bridge.server:app --host 127.0.0.1 --port $BPORT >"$TMP/bridge.log" 2>&1 &
BRIDGE=$!
ok=0
for _ in $(seq 1 300); do
  if curl -sf "http://127.0.0.1:$BPORT/healthz" 2>/dev/null | grep -qE '"ready": *true,"servers"'; then ok=1; break; fi
  kill -0 "$BRIDGE" 2>/dev/null || break
  sleep 0.2
done
[ "$ok" = 1 ] || { echo "ABORT: bridge not ready"; cat "$TMP/bridge.log"; exit 1; }
if [ "$ACTION" = qos ]; then
  # shellcheck disable=SC2086
  "$PY" -m experiments.agent_trace.qos_replay --out "$OUT" --fs-root "$TMP/files" \
    --bridge "http://127.0.0.1:$BPORT/mcp" ${REPLAY_ARGS:-}
  exit 0
fi
if [ "$ACTION" = replay ]; then
  # shellcheck disable=SC2086
  "$PY" -m experiments.agent_trace.replay --out "$OUT" --fs-root "$TMP/files" \
    --bridge "http://127.0.0.1:$BPORT/mcp" ${REPLAY_ARGS:-}
  exit 0
fi
"$PY" -m experiments.agent_trace.record --suite "$SUITE" --out "$OUT" --fs-root "$TMP/files" \
  --bridge "http://127.0.0.1:$BPORT/mcp" --model "${MODEL:-qwen3:8b}" --reps "${REPS:-1}" \
  ${TASKS:+--tasks "$TASKS"}
"$PY" -m experiments.agent_trace.summarize "$OUT"
