# MCP-QoS — dev convenience targets (Phase 0 / Phase 1 slice).
# Single-machine path uses a venv; full stack uses docker compose (added per phase).

PY := python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: venv server proxy load smoke e1 e6 e7 e8 e9 e11 e12 e13 sim lab lab-web lab-build pg pg-down pg-local pg-local-down api clean figures stats paper novelty handbook latex test

# ---- Paper artifacts (regenerate figures + stats tables from saved results/) --------
# figures -> paper/figures/*.{pdf,png} ; stats -> paper/tables/evaluation.md
figures:
	$(BIN)/python -m analysis.figures --results results --out paper/figures

stats:
	$(BIN)/python -m analysis.report --results results --out paper/tables/evaluation.md

paper: figures stats
	@echo "Paper artifacts rebuilt: paper/figures/ + paper/tables/evaluation.md"

# ---- Multi-rep across-run tables (P8 / Gate G7) ----
stats-all:
	.venv/bin/python -m experiments.repeat --exp e7  --aggregate-only
	.venv/bin/python -m experiments.repeat --exp e9  --aggregate-only
	.venv/bin/python -m experiments.repeat --exp e12 --aggregate-only
	.venv/bin/python -m experiments.repeat --exp e15 --aggregate-only
	@echo "All across-rep tables written to paper/tables/reps_*.md"

# ---- Novelty sweep (reproducible arXiv related-work re-run before submission) ----
# Replays the frozen query set from scripts/arxiv_sweep.py -> results/arxiv_sweep.csv.
novelty:
	.venv/bin/python scripts/arxiv_sweep.py
	@echo "Novelty sweep written to results/arxiv_sweep.csv — see docs/16-novelty-audit.md"

# ---- LaTeX paper (compile main.tex with tectonic, two passes for cross-references) ----
latex: paper
	cd paper/tex && tectonic main.tex && tectonic main.tex
	@echo "Paper compiled: paper/tex/main.pdf"

# ---- Unit tests ----
test:
	.venv/bin/python -m pytest tests/ -v --tb=short
	@echo "All tests passed"

# ---- Research Handbook (render the ~70-page B&W book from handbook/*.md to a PDF) ----
# Prefers a local WeasyPrint renderer (handbook/build_pdf.py — greyscale stylesheet, no LaTeX;
# deps: `brew install pango` + `pip install markdown weasyprint`) if present, else falls back
# to pandoc + a TeX engine. The `report` class is already monochrome. Not committed: the PDF
# and build_pdf.py are gitignored (regenerable local artifacts).
handbook:
	@if [ -f handbook/build_pdf.py ]; then \
		DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib:$$DYLD_FALLBACK_LIBRARY_PATH $(BIN)/python handbook/build_pdf.py ; \
	elif command -v pandoc >/dev/null 2>&1 ; then \
		cd handbook && pandoc 00-front-matter.md vol1-foundations/0*.md vol2-architecture/0*.md \
			vol3-evaluation/*.md vol4-lab-ops/*.md --toc --toc-depth=2 --number-sections \
			-V documentclass=report -V geometry:margin=1in -o MCP-QoS-Handbook.pdf && \
			echo "Handbook rendered: handbook/MCP-QoS-Handbook.pdf" ; \
	else echo "Need handbook/build_pdf.py (WeasyPrint) or pandoc — see handbook/README.md"; exit 1 ; fi

# Phase 3 / Gate G3: validate the queueing model (C-B) end-to-end (local PG, saturating regime).
e6:
	bash scripts/validate_model.sh

# Phase 4 / Gate G4: QPC controller vs static placements across regimes (E7 / F6).
e7:
	bash scripts/run_e7.sh

# Phase 5 / Gate G5: validate the discrete-event twin (C-E) vs MVA and the real backend (E8 / F8).
e8 sim:
	bash scripts/validate_sim.sh

# Phase 6 / Gate G6: adaptation under a mid-run capacity shift, QPC vs static (E9 / F7).
e9:
	bash scripts/run_e9.sh

# E11 / external validity: MCP-QoS in front of REAL off-the-shelf MCP servers (filesystem +
# postgres) hitting a real local Postgres, via the stdio↔HTTP bridge. Needs Node/npx + local PG.
e11:
	bash scripts/run_e11.sh

# E12: blind backend-capacity identification on real MCP servers (extends E11). Runs the QPC
# blind, then a fine-grained cap sweep for the ground-truth knee, then F11 + the verdict.
e12:
	bash scripts/run_e12.sh

# E13: mechanism ablation (RQ8) — needs the proxy+reference server+PG stack up.
e13:
	.venv/bin/python -m experiments.e13_ablation

# E-adversarial: trust layer under adversarial load — needs proxy + TRUST_ENABLED=1.
e-adversarial:
	.venv/bin/python -m experiments.e_adversarial

# Research Laboratory (React frontend + FastAPI backend).
#   make lab-web   dev: Vite dev server on :5175, proxies /api and /ws → the backend (fast HMR)
#   make lab-build build the React app into lab/web/dist
#   make lab       backend on :8100; serves the built React app at / (run lab-build first)
LAB_PORT ?= 8100
lab:
	@echo "MCP-QoS Research Laboratory (backend + built UI) -> http://127.0.0.1:$(LAB_PORT)"
	$(BIN)/uvicorn lab.server:app --host 127.0.0.1 --port $(LAB_PORT)

lab-web:
	@echo "Lab frontend (dev) -> http://127.0.0.1:5175  (backend must be running: make lab)"
	cd lab/web && npm install && npm run dev -- --port 5175 --strictPort

lab-build:
	cd lab/web && npm install && npm run build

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

# Docker-free alternative: spin a throwaway Postgres cluster under .localpg on :5433 using
# an already-installed server (no daemon needed). Trust auth; the current OS user is the
# superuser, so point the reference server at it with:
#   make server DATABASE_URL=postgresql://$(USER)@127.0.0.1:5433/mcpqos
# Override PGBIN if your install lives elsewhere. Tear down with `make pg-local-down`.
PGBIN ?= /Library/PostgreSQL/18/bin
LOCALPG := .localpg
pg-local:
	@test -d $(LOCALPG) || $(PGBIN)/initdb -A trust -U $(USER) -D $(LOCALPG) >/dev/null
	@$(PGBIN)/pg_ctl -D $(LOCALPG) -l $(LOCALPG)/server.log \
		-o "-p 5433 -k /tmp -c listen_addresses=127.0.0.1" start 2>/dev/null || true
	@for i in $$(seq 1 30); do $(PGBIN)/pg_isready -h 127.0.0.1 -p 5433 >/dev/null 2>&1 && break; sleep 1; done
	@$(PGBIN)/createdb -h 127.0.0.1 -p 5433 mcpqos 2>/dev/null || true
	@$(PGBIN)/psql -q -h 127.0.0.1 -p 5433 -d mcpqos -f backends/postgres/schema.sql
	@echo "local postgres ready on 5433 (DATABASE_URL=postgresql://$(USER)@127.0.0.1:5433/mcpqos)"

pg-local-down:
	@$(PGBIN)/pg_ctl -D $(LOCALPG) stop -m fast 2>/dev/null || true
	@rm -rf $(LOCALPG)
	@echo "local postgres stopped and $(LOCALPG) removed"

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
