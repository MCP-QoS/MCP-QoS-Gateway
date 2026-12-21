# 03 — Getting Started

## Requirements

- **Python 3.11+** (developed on 3.11; the code uses `from __future__ import annotations`
  and PEP 604 unions).
- **PostgreSQL** for the real-backend experiments. Either:
  - Docker (`make pg` — a throwaway container on port 5433), or
  - a local install (`make pg-local` — a throwaway cluster under `.localpg/` on port 5433,
    no daemon needed). Override the binary path with `PGBIN` (default
    `/Library/PostgreSQL/18/bin`).
- No GPU. LLM inference is modeled as parameterized delay/cost, not run.

## Install

```bash
make venv        # creates .venv and installs requirements.txt
```

That gives you FastAPI, uvicorn, httpx, and asyncpg (the last is lazy-imported and only
needed when a database is configured). Heavier deps (SimPy, OR-Tools) come in later phases.

## The 60-second smoke test (Gate G0)

```bash
make smoke
```

This starts the reference server and proxy as subprocesses, sends one JSON-RPC round-trip
through the proxy, verifies the latency decomposer wrote a trace row, and tears everything
down. Expect `GATE G0 PASSED`.

> **Port 8000 busy?** If another app holds port 8000 the health check would be answered by
> the wrong server. Run it on free ports:
> ```bash
> SMOKE_PROXY_PORT=8010 SMOKE_SERVER_PORT=8011 .venv/bin/python scripts/smoke_test.py
> ```
> The smoke test also verifies the responder is actually the mcp-qos proxy.

## Run the stack by hand

Three shells (no database needed — the server falls back to simulated latency):

```bash
make server                        # terminal 1 — reference MCP server on :8001
make proxy                         # terminal 2 — MCP-QoS proxy on :8000
make load N=20 TIER=interactive    # terminal 3 — 20 concurrent agents through the proxy
```

`make load` accepts `N` (agents), `TIER` (interactive/batch/background), and `CALLS`
(calls per agent). It prints p50/p95/p99 and writes a CSV.

## Run with real contended backends

The degradation cliff only appears with a real bounded backend. Bring up Postgres and the
API stub:

```bash
make pg-local                                                      # local PG on :5433 (or: make pg for Docker)
make api                                                           # rate-limited API stub on :8002
make server DATABASE_URL=postgresql://$USER@127.0.0.1:5433/mcpqos  # server → local PG
make proxy                                                         # proxy on :8000

# db-heavy sweep — watch p99 cliff once N crosses the pool size (default pool = 8):
for n in 1 4 8 16 32 64; do make load N=$n TIER=batch CALLS=10; done

make pg-local-down                                                 # tear down the throwaway cluster
```

## Reproduce each phase / gate in one command

| Command | Gate | What it does |
|---|---|---|
| `make smoke` | **G0** | Stateless round-trip + trace verification |
| `make e1` | G1 | Degradation sweep N = 1,5,10,25,50 → F1 table (server + proxy must be running) |
| `make e6` | **G3** | Local PG + server + E6 queueing-model validation (saturating regime), then teardown |
| `make e7` | **G4** | Local PG + API stub + baseline/static8/static4/qpc across 2 regimes, then the G4 report |

`make e6` and `make e7` are fully self-contained: they start their own backends, run, and
tear down. `make e1` expects a running server + proxy (it drives load through them).

## The Phase-2 mixed-tier comparison (E4)

Shows WFQ + admission protecting interactive under the cliff. Requires the multi-process
load generator (one OS process per agent) — see the note in
[06 — Backends & Workload](06-backends-and-workload.md) on why.

```bash
make pg-local && make api &                                          # backends
make server DATABASE_URL=postgresql://$USER@127.0.0.1:5433/mcpqos    # server → local PG
QOS_ENABLED=0 MCP_TRACE_PATH=results/e04/trace_baseline.jsonl make proxy # baseline proxy, then:
python -m experiments.e4_qos_compare --interactive 8 --batch 28 --background 28 \
    --calls 12 --multiprocess --label baseline
QOS_ENABLED=1 MCP_TRACE_PATH=results/e04/trace_qos.jsonl make proxy      # qos proxy, then re-run --label qos
python -m analysis.e4_compare                                        # regenerate both tables from saved CSVs
make pg-local-down
```

## Full-stack topology (optional)

```bash
docker compose up   # proxy + server + redis + postgres + prometheus + grafana
```

This boots the whole topology so services are in place; the single-machine `make` path is
the primary dev loop. See [`../docker-compose.yml`](../docker-compose.yml).

## All `make` targets

| Target | Purpose |
|---|---|
| `make venv` | Create `.venv`, install deps |
| `make server` | Run the reference MCP server (`:8001`); honors `DATABASE_URL`, `PG_POOL_MAX` |
| `make proxy` | Run the MCP-QoS proxy (`:8000`); honors `QOS_ENABLED`, `MCP_TRACE_PATH` |
| `make load` | N-agent load through the proxy; `N=`, `TIER=`, `CALLS=` |
| `make smoke` | Gate G0 smoke test |
| `make e1` | E1 degradation sweep + F1 table |
| `make e6` | Gate G3 queueing-model validation (self-contained) |
| `make e7` | Gate G4 controller vs static (self-contained) |
| `make e8` | Gate G5 simulator validation (engine sanity + sim-vs-rig) |
| `make e9` | Gate G6 adaptation under a mid-run capacity shift |
| `make sim` | Large-scale simulator sweeps → `results/simulation/sim_*.csv` |
| `make pg` | Start + seed Postgres in Docker (`:5433`) |
| `make pg-down` | Stop the Docker Postgres |
| `make pg-local` | Start + seed a Docker-free local Postgres cluster (`:5433`) |
| `make pg-local-down` | Stop and remove the local cluster |
| `make api` | Run the rate-limited API stub (`:8002`) |
| `make lab-build` | Build the React lab (`lab/web` → `dist`) |
| `make lab` | Serve the built lab UI + telemetry at `http://127.0.0.1:8100` |
| `make lab-web` | Vite dev server (hot reload) on `:5175`, proxies `/api /ws /paper` → backend |
| `make figures` | Regenerate `results/figures/*.{pdf,png}` from saved `results/` |
| `make stats` | Regenerate `results/tables/evaluation.md` (bootstrap CIs, MWU, Cliff's δ) |
| `make paper` | `figures` + `stats` (all paper artifacts) |
| `make clean` | Remove `.venv`, `results`, caches |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `GATE G0 FAILED: proxy did not become healthy` | Another app holds port 8000 | Use `SMOKE_PROXY_PORT`/`SMOKE_SERVER_PORT` overrides |
| No cliff, every request fast | No real backend (server using simulated latency) | Start `make pg`/`make pg-local` and pass `DATABASE_URL` to `make server` |
| Complex query too fast to saturate | Modern Postgres aggregates 50k rows in ~5 ms | Set `DB_COMPLEX_FACTOR=8` (E7 does this automatically; ~40 ms service time) |
| E4 shows no QoS gain end-to-end | Single-event-loop load generator is the bottleneck | Add `--multiprocess` (one OS process per agent) |
| `Postgres unavailable, using simulated DB latency` | `DATABASE_URL` unset or asyncpg failed | Set `DATABASE_URL`; check the cluster is up on `:5433` |

See [09 — Configuration](09-configuration.md) for every environment variable.
