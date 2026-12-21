#!/usr/bin/env bash
# Phase 3 / Gate G3: validate the queueing model (C-B) against the real backend.
# Brings up a Docker-free local Postgres, runs the reference server, runs E6 in the
# saturating regime (pool=4, think=0) where the backend is the clear bottleneck, then
# tears down. One-command reproducibility for the model-validation result.
#
#   bash scripts/validate_model.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"

C="${C:-4}"            # backend / pool capacity
THINK_MS="${THINK_MS:-0}"
CALLS="${CALLS:-40}"
NS="${NS:-1,2,4,6,8,12,16,24,32}"

cleanup() { kill "${SRV:-}" 2>/dev/null || true; make pg-local-down >/dev/null 2>&1 || true; }
trap cleanup EXIT

make pg-local >/dev/null 2>&1
echo "local postgres up on :5433"
export DATABASE_URL="postgresql://$USER@127.0.0.1:5433/mcpqos" PG_POOL_MAX="$C"
.venv/bin/python -m uvicorn mcp_servers.reference_server:app --host 127.0.0.1 --port 8001 \
    >/tmp/mcpqos_srv.log 2>&1 &
SRV=$!
for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 && break; sleep 0.3; done
H=$(curl -s http://127.0.0.1:8001/healthz)
echo "health: $H"
echo "$H" | grep -q '"postgres":true' || { echo "ABORT: Postgres not connected"; tail -4 /tmp/mcpqos_srv.log; exit 1; }

.venv/bin/python -m experiments.e6_model_validation --target http://127.0.0.1:8001/mcp \
    --tool db_query_complex --c "$C" --think-ms "$THINK_MS" --calls "$CALLS" --ns "$NS"
