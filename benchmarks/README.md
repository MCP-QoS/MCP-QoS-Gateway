# Benchmarks

Reproducible benchmark drivers for MCP-QoS, organised by contended backend. Each writes raw
per-call latencies and a per-interval controller decision log to `results/`, from which the
analysis pipeline (`make figures`, `make stats`) regenerates every figure and table — no number
is hand-entered.

| Backend / workload | Driver | Research question |
|---|---|---|
| **postgres** — connection pool | `scripts/run_e7.sh` (RQ4), `scripts/run_e12.sh` (RQ7 blind ID) | Does the controller match/beat static caps, and identify an undisclosed pool? |
| **filesystem + postgres** — real MCP servers | `scripts/run_e11.sh` | Does it work in front of unmodified off-the-shelf servers? |
| **http** — rate-limited API | `scripts/run_e15.sh` | Blind identification on a *ceiling*, not a pool (second backend family). |
| **burst** — background flood | `scripts/run_e14.sh` | Is interactive protected under a bursty flood? |
| **adaptive** — mid-run capacity shift | `scripts/run_e9.sh` (RQ6) | Does it re-identify and recover after a capacity cut? |

## Running

```bash
make venv
make pg-local                 # local Postgres for the DB-backed benchmarks (no Docker)
REPS=5 bash scripts/run_e7.sh # example: 5 repetitions with Student-t CIs
make paper                    # regenerate figures + stats from results/
```

Methodology (warm-up exclusion, non-parametric statistics, multi-rep CIs) is documented in
[`docs/07-experiments-and-gates.md`](../docs/07-experiments-and-gates.md). Aggregated across-run
tables are written to `results/tables/reps_*.md`.
