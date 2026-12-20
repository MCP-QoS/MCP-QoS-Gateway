#!/usr/bin/env bash
# E17: identifier x tier weights (docs/22). Fresh server + proxy per run; seeded random order.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python; PGBIN="${PGBIN:-/Library/PostgreSQL/18/bin}"
REPS="${REPS:-5}"; OUT="${OUT:-results/e17}"; LOGS="$(mktemp -d)"
for p in 5433 8001 8002 8010; do
  if lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null; then echo "ABORT: port $p in use"; exit 1; fi
done
stop() { for p in "$@"; do [ -z "$p" ] || { kill "$p" 2>/dev/null || true; wait "$p" 2>/dev/null || true; }; done; }
cleanup() { stop "${PROXY:-}" "${SRV:-}" "${API:-}"; make pg-local-down >/dev/null 2>&1 || true; }
trap cleanup EXIT
ready() { for _ in $(seq 1 100); do curl -sf "$1" 2>/dev/null | grep -q "$2" && return 0; sleep 0.1; done; echo "ABORT: $1"; cat "$LOGS"/*; exit 1; }
make pg-local >/dev/null 2>&1
API_CONCURRENCY=8 $PY -m uvicorn backends.api_stub.server:app --port 8002 >"$LOGS/api" 2>&1 & API=$!
$PY - "$REPS" "${SEED:-17}" "${POLICIES:-qpc_tiered qpc_equal grad_tiered grad_equal oracle_tiered}" <<'P' >"$LOGS/plan"
import random, sys
r = random.Random(int(sys.argv[2]))
for k in range(int(sys.argv[1])):
    c = [(g, n, p) for g, n in (("cliff", 8), ("mismatch", 1))
         for p in sys.argv[3].split()]
    r.shuffle(c)
    for x in c: print(k, *x)
P
mkdir -p "$OUT"; cp "$LOGS/plan" "$OUT/plan.txt"
while read -r rep regime pool policy <&3; do
  stop "${PROXY:-}" "${SRV:-}"
  $PGBIN/psql -q -h 127.0.0.1 -p 5433 -d mcpqos -c "TRUNCATE events;"
  DATABASE_URL="postgresql://$USER@127.0.0.1:5433/mcpqos" PG_POOL_MAX=$pool DB_COMPLEX_FACTOR=8 \
    API_STUB_URL=http://127.0.0.1:8002/call $PY -m uvicorn mcp_servers.reference_server:app --port 8001 >"$LOGS/srv" 2>&1 & SRV=$!
  QOS_ENABLED=0 MCP_TRACE_PATH="$LOGS/trace" $PY -m uvicorn dataplane.proxy:app --port 8010 >"$LOGS/proxy" 2>&1 & PROXY=$!
  ready http://127.0.0.1:8001/healthz '"postgres":true'; ready http://127.0.0.1:8010/healthz '"qos_enabled"'
  $PY -m experiments.e17_identifier_weights --regime $regime --pool $pool --policy $policy \
    --warmup "${WARMUP:-18}" --duration "${DURATION:-25}" --out "$OUT/rep$rep"
done 3<"$LOGS/plan"
echo E17-COMPLETE
