#!/usr/bin/env bash
# Phase 5 / Gate G5: validate the discrete-event twin against the real backend.
#
# Brings up a Docker-free local Postgres + the reference server, runs the E8 sim
# validation in the saturating regime (pool=4, think=0) where the backend is the clear
# bottleneck — the SAME regime as the analytical model's Gate G3 — then tears down.
# Calibrates the sim's service time + spread from the uncontended N=1 point and reports
# MAPE of sim R(N) vs measured R(N). Also runs the no-backend engine sanity check first.
#
# DB_COMPLEX_FACTOR defaults to 1 (the light query, matching G3, ~6ms service, MAPE ~10%).
# Set DB_COMPLEX_FACTOR=8 for the heavy-analytics stress (~34ms service): the sim still
# passes (MAPE ~18%) but underpredicts the tail, exposing the real backend's super-linear
# degradation under load that the constant-S model cannot track (the honest limitation,
# same family as G3's constant-S note).
#
#   bash scripts/validate_sim.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
PY=.venv/bin/python

C="${C:-4}"
THINK_MS="${THINK_MS:-0}"
CALLS="${CALLS:-40}"
NS="${NS:-1,2,4,6,8,12,16,24,32}"
DIST="${DIST:-lognormal}"

# 1. Engine sanity (no backend): sim vs analytical MVA.
$PY -m experiments.e8_sim_validation --mode engine --ns "$NS" --c "$C" \
    --think-ms "$THINK_MS" --service-ms 40

# 2. Gate G5: sim vs the real rig.
cleanup() { kill "${SRV:-}" 2>/dev/null || true; make pg-local-down >/dev/null 2>&1 || true; }
trap cleanup EXIT

make pg-local >/dev/null 2>&1
echo "local postgres up on :5433"
export DATABASE_URL="postgresql://$USER@127.0.0.1:5433/mcpqos" PG_POOL_MAX="$C" DB_COMPLEX_FACTOR="${DB_COMPLEX_FACTOR:-1}"
$PY -m uvicorn mcp_servers.reference_server:app --host 127.0.0.1 --port 8001 \
    >/tmp/mcpqos_srv.log 2>&1 &
SRV=$!
for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8001/healthz >/dev/null 2>&1 && break; sleep 0.3; done
curl -s http://127.0.0.1:8001/healthz | grep -q '"postgres":true' \
    || { echo "ABORT: Postgres not connected"; tail -4 /tmp/mcpqos_srv.log; exit 1; }

$PY -m experiments.e8_sim_validation --mode testbed --target http://127.0.0.1:8001/mcp \
    --tool db_query_complex --c "$C" --think-ms "$THINK_MS" --calls "$CALLS" --ns "$NS" --dist "$DIST"
