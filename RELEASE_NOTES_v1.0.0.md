# MCP-QoS v1.0.0

**A QoS runtime and adaptive capacity-identification framework for MCP tool serving.**

MCP-QoS keeps a latency-critical interactive tier fast when many agents share bounded backends,
by identifying each backend's real concurrency online (active probing) and placing QoS —
weighted-fair queueing + per-backend admission — where the contention actually is.

## Highlights

- **`mcpqos` CLI** — one command to run the runtime and reproduce results:
  - `mcpqos doctor` — environment readiness check
  - `mcpqos serve` — reference MCP server + payload-semantic proxy + QoS Placement Controller;
    exposes an MCP endpoint at `http://127.0.0.1:8010/mcp`
  - `mcpqos benchmark <e7|e9|e15|…>` — run an experiment end to end
  - `mcpqos lab` — the React Research Lab
- **Docker** — `docker compose up` brings up the runtime + Postgres; the image defaults to
  `mcpqos serve`. Observability (Prometheus/Grafana/Redis) is behind a `--profile observability`.
- **Reproducible evaluation** — every figure and table regenerates from saved data; multi-rep
  runs report Student-t confidence intervals.
- **Continuous integration** — lint, build/import, and Gate-G0 smoke test on every push.

## What's inside

- Data plane: payload-semantic classifier, virtual-time WFQ/SFQ scheduler, per-backend
  admission, latency decomposer.
- Control plane: online estimator, active capacity probe, load-dependent MVA queueing model,
  placement optimizer, receding-horizon QPC loop.
- Calibrated SimPy digital twin; closed-loop load generators; a stateless reference MCP server;
  a stdio↔HTTP bridge for the official filesystem/PostgreSQL MCP servers.
- Experiments **E1–E15** (cliff, model validation, controller vs static, simulator, capacity
  shift, real MCP servers, blind identification on a pool **and** a rate-limited API, mechanism
  ablation, bursty load) with multi-rep statistics.

## Validation

Gates **G0–G6 PASS**: end-to-end round trip; proxy overhead < 5 ms p99 (0.35 ms);
queueing-model MAPE 2.65% (7.4% in initial prototype); controller vs static caps; simulator MAPE 5.5%; adaptation under a
mid-run capacity shift (static drops to 6% compliance, controller holds 99.6%).

## Honest scope

Single-testbed evaluation on two backend families (a connection pool and a rate-limited API).
Capacity identification is grid-bounded (can under- or over-estimate an off-grid knee); the
interactive SLO is nonetheless held in every reported run. See the paper's limitations and
[docs/10-roadmap.md](docs/10-roadmap.md).

## Install

```bash
pip install -e .        # or: make venv
mcpqos doctor
mcpqos serve
```

## Assets

- Source (this tag)
- Research Handbook PDF (`handbook/MCP-QoS-Handbook.pdf`)
- Docker image: `docker build -t mcp-qos .`

**License:** MIT.
