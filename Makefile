# MCP-QoS — dev convenience targets (Phase 0 / Phase 1 slice).
# Single-machine path uses a venv; full stack uses docker compose (added per phase).

PY := python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: venv server proxy load smoke e1 pg pg-down api clean

# --- Phase 1 shared backends ------------------------------------------------
# Start + seed a bounded Postgres (host port 5433 to avoid local 5432 clashes).
pg:
	docker rm -f mcpqos-pg 2>/dev/null || true
	docker run -d --name mcpqos-pg -e POSTGRES_PASSWORD=mcpqos -e POSTGRES_DB=mcpqos -p 5433:5432 postgres:16-alpine
	@for i in $$(seq 1 30); do docker exec mcpqos-pg pg_isready -U postgres >/dev/null 2>&1 && break; sleep 1; done
	docker exec -i mcpqos-pg psql -U postgres -d mcpqos < backends/postgres/schema.sql
	@echo "postgres ready on 5433 (DATABASE_URL=postgresql://postgres:mcpqos@127.0.0.1:5433/mcpqos)"

pg-down:
	docker rm -f mcpqos-pg 2>/dev/null || true

# Rate-limited API stub (bounded concurrency = real contention).
api:
	API_CONCURRENCY=8 $(BIN)/uvicorn backends.api_stub.server:app --host 127.0.0.1 --port 8002

venv:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q -r requirements.txt
	@echo "venv ready: source $(BIN)/activate"

# Reference server. With backends running (make pg / make api) it uses real Postgres +
# the API stub; otherwise it falls back to simulated latency.
DATABASE_URL ?= postgresql://postgres:mcpqos@127.0.0.1:5433/mcpqos
PG_POOL_MAX ?= 8
server:
	DATABASE_URL=$(DATABASE_URL) PG_POOL_MAX=$(PG_POOL_MAX) API_STUB_URL=http://127.0.0.1:8002/call \
		$(BIN)/uvicorn mcp_servers.reference_server:app --host 127.0.0.1 --port 8001

proxy:
	$(BIN)/uvicorn dataplane.proxy:app --host 127.0.0.1 --port 8000

# N concurrent agents through the proxy (override: make load N=20 TIER=interactive)
N ?= 1
TIER ?= interactive
CALLS ?= 5
load:
	$(BIN)/python -m load_generator.runner --n $(N) --calls $(CALLS) --tier $(TIER) \
		--target http://127.0.0.1:8000/mcp --out results/load_n$(N)_$(TIER).csv

# Gate G0: bring up server+proxy, push one round-trip, verify trace, tear down.
smoke:
	$(BIN)/python scripts/smoke_test.py

# E1 sweep through the proxy (server+proxy must be running in other shells)
e1:
	@for n in 1 5 10 25 50; do \
		$(BIN)/python -m load_generator.runner --n $$n --calls 10 --tier interactive \
			--target http://127.0.0.1:8000/mcp --out results/e1_n$$n.csv ; \
	done
	$(BIN)/python -m analysis.plot_degradation --results results --glob "e1_n*.csv"

clean:
	rm -rf $(VENV) results paper/figures/*.png __pycache__ */__pycache__
