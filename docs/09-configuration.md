# 09 — Configuration

Every environment variable, port, and tunable, in reference tables. Defaults are what the
code uses when the variable is unset.

## Ports

| Port | Service | Notes |
|--:|---|---|
| 8000 | MCP-QoS proxy | default; overridable per experiment (`PROXY_PORT`, `SMOKE_PROXY_PORT`) |
| 8001 | reference MCP server | |
| 8002 | rate-limited API stub | |
| 5433 | Postgres | host port (avoids clashing with a local 5432) |
| 8010 | proxy (E7 / manual) | E7 uses 8010 to dodge foreign apps on 8000 |
| 6379 / 9090 / 3000 | redis / prometheus / grafana | docker-compose only |

## Reference MCP server — [`mcp_servers/reference_server.py`](../mcp_servers/reference_server.py)

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | *(unset)* | Postgres DSN; if unset, DB tools use simulated latency |
| `PG_POOL_MAX` | `10` | **bounded connection pool size — the contention knob** |
| `DB_COMPLEX_FACTOR` | `1` | times `db_query_complex` scans `docs` in one statement (8 ≈ 40 ms) |
| `API_STUB_URL` | *(unset)* | API-stub endpoint; if unset, `slow_api` is simulated |
| `MCP_LATENCY_MULTIPLIER` | `1.0` | multiply simulated-fallback latencies |

## Proxy — [`dataplane/proxy.py`](../dataplane/proxy.py)

| Variable | Default | Meaning |
|---|---|---|
| `QOS_ENABLED` | `0` | initial mode: `0` baseline FIFO, `1` WFQ + admission (controller can flip at runtime) |
| `TOKEN_BUCKET_ENABLED` | `0` | enable per-tier token-bucket policing in the QoS path |
| `MCP_SERVER_URL` | `http://127.0.0.1:8001/mcp` | target MCP server |
| `MCP_TRACE_PATH` | `results/scratch/proxy_trace.jsonl` | latency-decomposition trace output |

## Scheduler — [`dataplane/scheduler.py`](../dataplane/scheduler.py)

| Variable | Default | Meaning |
|---|---|---|
| `QOS_CAP_<BACKEND>` | per-backend default | override a gate's admission capacity, e.g. `QOS_CAP_POSTGRES=4` |

Default capacities: `postgres` 8, `external_api` 8, `fs` 64, unknown 32. Default WFQ weights:
interactive 8, batch 5, background 1. Both are overwritten by the controller at runtime.

## API stub — [`backends/api_stub/server.py`](../backends/api_stub/server.py)

| Variable | Default | Meaning |
|---|---|---|
| `API_CONCURRENCY` | `8` | in-flight slots **C** |
| `API_QUEUE_MAX` | `64` | max waiting before HTTP 429 (**K**) |
| `API_BASE_MS` | `80` | mean service time |
| `API_JITTER_MS` | `20` | service-time stddev |

Runtime control: `POST /admin/concurrency {"value": N}` resizes `C` live (the E9 capacity-shift
injector); `GET /healthz` reports `concurrency`, `in_use`, `waiting`.

## QPC controller — [`control/qpc_controller.py`](../control/qpc_controller.py)

CLI flags (`python -m control.qpc_controller …`):

| Flag | Default | Meaning |
|---|---|---|
| `--proxy` | `http://127.0.0.1:8010` | proxy base URL |
| `--interval` | `1.0` | control interval (seconds) |
| `--window` | `2.0` | telemetry window queried from `/control/state` (seconds) |
| `--epsilon` | `0.05` | hysteresis: min predicted-objective improvement to re-place |
| `--dwell` | `3` | min intervals between changes / per probe step (regime change overrides) |
| `--budget-cap` | `32` | max admission cap per backend |
| `--duration` | `0` | seconds to run (`0` = forever) |
| `--log` | `results/scratch/qpc_log.jsonl` | per-interval decision log |
| `--explore-weights` | off | also search weight presets (experimental; see the optimizer note) |

## Smoke test — [`scripts/smoke_test.py`](../scripts/smoke_test.py)

| Variable | Default | Meaning |
|---|---|---|
| `SMOKE_PROXY_PORT` | `8000` | proxy port (override when 8000 is busy) |
| `SMOKE_SERVER_PORT` | `8001` | server port |

## E7 driver — [`scripts/run_e7.sh`](../scripts/run_e7.sh)

| Variable | Default | Meaning |
|---|---|---|
| `REGIMES` | `cliff:8 mismatch:1` | space-separated `name:pool` regimes |
| `POLICIES` | `baseline static8 static4 qpc` | policies to run |
| `I` / `B` / `BG` | `8` / `28` / `28` | agents per tier (interactive/batch/background) |
| `DURATION` | `25` | measured seconds per policy |
| `WARMUP` | `18` | initial seconds discarded (covers QPC convergence) |
| `PROXY_PORT` | `8010` | proxy port |
| `DB_COMPLEX_FACTOR` | `8` | passed to the server (realistic ~40 ms analytics) |
| `PGBIN` | `/Library/PostgreSQL/18/bin` | local Postgres binary directory |

## E9 driver — [`scripts/run_e9.sh`](../scripts/run_e9.sh)

| Variable | Default | Meaning |
|---|---|---|
| `POLICIES` | `static qpc` | policies to run |
| `C_HI` / `C_LO` | `8` / `2` | API-stub concurrency before / after the shift |
| `I` / `BG` | `4` / `24` | interactive / background agents |
| `PROXY_PORT` | `8010` | proxy port |

## Makefile — [`Makefile`](../Makefile)

| Variable | Default | Meaning |
|---|---|---|
| `N` | `1` | agents (for `make load`) |
| `TIER` | `interactive` | tier (for `make load`) |
| `CALLS` | `5` | calls per agent (for `make load`) |
| `DATABASE_URL` | `postgresql://postgres:mcpqos@127.0.0.1:5433/mcpqos` | server DSN |
| `PG_POOL_MAX` | `8` | pool size for `make server` |
| `PGBIN` | `/Library/PostgreSQL/18/bin` | local Postgres binaries (`make pg-local`) |

## `validate_model.sh` (E6) — [`scripts/validate_model.sh`](../scripts/validate_model.sh)

| Variable | Default | Meaning |
|---|---|---|
| `C` | `4` | backend / pool capacity |
| `THINK_MS` | `0` | think time |
| `CALLS` | `40` | calls per agent |
| `NS` | `1,2,4,6,8,12,16,24,32` | agent-count sweep |

## Quick recipes

```bash
# proxy in QoS mode, custom postgres cap, custom trace
QOS_ENABLED=1 QOS_CAP_POSTGRES=4 MCP_TRACE_PATH=results/t.jsonl make proxy

# server on a pool of 1 with heavy analytics queries
make server PG_POOL_MAX=1 DB_COMPLEX_FACTOR=8

# E7 with only the hard regime, longer measurement
REGIMES="mismatch:1" DURATION=40 WARMUP=20 bash scripts/run_e7.sh

# controller against a manually started proxy on 8010, 30s
python -m control.qpc_controller --proxy http://127.0.0.1:8010 --duration 30 --dwell 3
```
