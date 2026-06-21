# MCP-QoS — dev convenience targets (Phase 0 / Phase 1 slice).
# Single-machine path uses a venv; full stack uses docker compose (added per phase).

PY := python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: venv server proxy load smoke e1 clean

venv:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q --upgrade pip
	$(BIN)/pip install -q -r requirements.txt
	@echo "venv ready: source $(BIN)/activate"

server:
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
