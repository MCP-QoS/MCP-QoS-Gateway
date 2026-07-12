<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-white.png">
  <img src="assets/logo-black.png" alt="MCP-QoS" width="130"/>
</picture>

# MCP-QoS

**A QoS Runtime and Adaptive Capacity-Identification Framework for Model Context Protocol (MCP) Tool Serving**

*When many agents share bounded backends, the backend — not the model — is the scarce resource. MCP-QoS keeps the interactive tier fast under contention by identifying each backend's real capacity online and placing QoS where it matters.*

[![PyPI](https://img.shields.io/pypi/v/mcp-qos?color=3775A9&label=pypi)](https://pypi.org/project/mcp-qos/)
[![Paper](https://img.shields.io/badge/paper-43pp%20draft-8A1538)](#research-highlights)
[![Handbook](https://img.shields.io/badge/handbook-4%20volumes-8A1538)](handbook/README.md)
[![Docs](https://img.shields.io/badge/docs-mkdocs-blue)](docs/README.md)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Artifact](https://img.shields.io/badge/artifact-reproducible-success)](#reproducibility)
[![DOI](https://img.shields.io/badge/DOI-pending-lightgrey)](CITATION.cff)
[![Gates](https://img.shields.io/badge/gates-G0%E2%80%93G6%20PASS-success)](#research-highlights)

</div>

---

## What is MCP-QoS?

**MCP-QoS** is a cross-layer quality-of-service system for the MCP tool-serving layer. In a
multi-agent deployment, many agents drive the same MCP servers and the same bounded backends
behind them (a PostgreSQL connection pool, a rate-limited API, a filesystem). Under
first-come-first-served forwarding, requests queue *inside* the backend where no proxy can
reorder them, and a latency-critical interactive agent stalls behind a batch flood — a
priority-inversion **latency cliff** (measured: interactive p99 ~12 ms → 1.4 s). MCP-QoS
inserts a **payload-semantic proxy** (classify → weighted-fair-queue → per-backend admission)
and a **QoS Placement Controller (QPC)** that **identifies each backend's effective concurrency
online by probing** and re-places enforcement to protect the interactive SLO — with no prior
knowledge of backend capacity. It ships with a calibrated discrete-event **digital twin** and a
React **Research Lab**.

---

## Key features

| | | |
|---|---|---|
| **Semantic classification** | **Adaptive QoS placement** | **Blind capacity identification** |
| Reads the MCP `tools/call` + tier header to classify by tier, backend, and read/write effect — what an opaque L4/L7 proxy cannot do. | A receding-horizon controller re-derives the enforcement config `(e, w, c)` every interval, with hysteresis + dwell for stability. | Discovers a backend's real concurrency by *actively probing* the admission cap for the throughput knee — no configuration, on pools **and** rate limits. |
| **Weighted fair queueing** | **Per-backend admission** | **Digital twin** |
| Start-time fair queueing per backend, tuned so a low-weight flood cannot erase interactive priority. | Relocates contention out of the opaque backend queue into the reorderable proxy queue. | Calibrated SimPy model (MAPE ≤ 20%) for scale sweeps beyond the physical rig. |
| **Real MCP validation** | **Statistical evaluation** | **Reproducible pipeline** |
| Runs in front of the *unmodified* official filesystem + PostgreSQL MCP servers. | Bootstrap / Wilson / Mann–Whitney / Cliff's δ within runs; Student-t across 5 reps. | Every figure and table regenerates from saved data — `make paper`. |

---

## Architecture

<div align="center">
<img src="assets/architecture.svg" alt="MCP-QoS architecture" width="880"/>
</div>

> **Data plane** (payload-semantic proxy): classify → WFQ → per-backend admission → forward to
> unmodified MCP servers. **Control plane** (QPC): estimator + capacity probe + queueing model +
> placement optimizer, closed over the data plane via one `/control/config` actuator. Telemetry
> flows up (`/control/state`); configuration flows down. Backends are metered, never modified.

---

## Quick start

Install the runtime + CLI from PyPI:

```bash
pip install mcp-qos        # installs the `mcpqos` CLI

mcpqos doctor              # check your environment is ready
mcpqos serve               # runtime up -> MCP endpoint at http://127.0.0.1:8010/mcp
```

Or clone the repo for the full artifact (experiments, Research Lab, figures):

```bash
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures
pip install -e .           # installs the `mcpqos` CLI  (or: make venv)
```

Point your agents' MCP client at `http://127.0.0.1:8010/mcp` and the proxy classifies,
schedules, and admits every `tools/call` — while the controller identifies backend capacity and
adapts online. Reproduce any result end to end:

```bash
mcpqos benchmark smoke     # Gate G0: end-to-end round trip
mcpqos benchmark e7        # controller vs static caps (RQ4)   [needs local Postgres]
mcpqos benchmark e15       # blind capacity ID on a rate-limited API backend
mcpqos lab                 # Research Lab UI -> http://127.0.0.1:8100
```

### With Docker

```bash
docker compose up          # MCP-QoS runtime + Postgres  ->  http://localhost:8010/mcp
# or just the image:
docker build -t mcp-qos . && docker run --rm -p 8010:8010 mcp-qos
```

---

## Results (measured, this repo)

Interactive tail latency and SLO attainment, in front of the **unmodified official PostgreSQL
MCP server** (5 repetitions, warm-up excluded):

| Metric | Baseline (FCFS) | **MCP-QoS** |
|---|---:|---:|
| Interactive p99 latency | 573 ms | **90 ± 4 ms** (≈ 8× lower) |
| Interactive SLO compliance | 21 % | **100 %** |
| Backend capacity | hand-guessed | **identified online** (probe) |
| Post-shift compliance (capacity cut mid-run) | 6 % ± 3 | **99.6 % ± 0.4** |
| Blind capacity ID (pool of 10 / API of 6) | — | **8 / 8** — SLO-safe, every run |

Under a background-flood burst, interactive compliance holds at **99 %** (138 ms) where FCFS
collapses to **57 %** (1245 ms). See the paper (§6) for the full evaluation.

<div align="center">
<img src="assets/figures/f6_qpc_vs_static.png" width="46%"/>
<img src="assets/figures/f_scale_heatmap.png" width="46%"/>
<br/>
<img src="assets/figures/f_latency_box.png" width="46%"/>
<img src="assets/figures/f_burst.png" width="46%"/>
</div>

---

## Research highlights

<div align="center">

| | | | |
|:-:|:-:|:-:|:-:|
| **8** research questions | **E1–E15** experiments | **28** figures | **11** tables |
| **43-pp** paper | Real MCP servers | Calibrated digital twin | Adaptive controller |

</div>

Validation gates **G0–G6 PASS** (round-trip; proxy overhead < 5 ms; queueing-model MAPE 2.7 %;
controller vs static; simulator MAPE 5.5 %; adaptation under shift). See
[`docs/07-experiments-and-gates.md`](docs/07-experiments-and-gates.md).

---

## Repository structure

```
dataplane/     payload-semantic proxy: classifier · WFQ/SFQ scheduler · per-backend admission · latency decomposer
control/       control plane: estimator · capacity probe · queueing model (MVA) · placement optimizer · QPC loop
simulator/     calibrated SimPy digital twin: des_model · calibrate · sweeps
experiments/   E1–E15 harnesses + multi-rep runners (repeat.py, agg_*.py)
analysis/      reproducible paper pipeline: figures.py · stats.py · report.py
backends/      api_stub (rate-limited) · postgres schema · mcp_bridge (stdio<->HTTP)
mcp_servers/   stateless reference MCP server (real backends or simulated latency)
load_generator/ closed-loop generators (one OS process per agent)
lab/           Research Lab: FastAPI backend (server.py) + React app (web/)
handbook/      ~70-page Research Handbook (4 volumes) + built PDF
docs/          architecture · control plane · data plane · theory · experiments · roadmap · glossary
scripts/       stack + experiment drivers (run_e7/e9/e11/e12/e15, gates)
```

---

## Installation

**Requirements:** Python 3.11+, `make`; PostgreSQL (optional, for measured experiments);
Node/npx (optional, for the real-MCP-server experiments); Node 18+ (optional, for the Lab UI).

```bash
make venv                                # or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/smoke_test.py   # Gate G0
```

See [`docs/03-getting-started.md`](docs/03-getting-started.md) for the full setup, including the
Docker-free local Postgres (`make pg-local`) and the real-MCP-server bridge.

---

## Examples

```bash
# 1. Bring up the stack and drive load through the proxy
make server &                      # stateless reference MCP server
make proxy &                       # MCP-QoS proxy (:8010)
make load                          # closed-loop mixed-tier agents

# 2. Watch the controller identify capacity and adapt (Research Lab)
make lab                           # http://127.0.0.1:8100 -> Workflow Studio / Digital Twin

# 3. Reproduce a result end-to-end
make e15                           # blind capacity ID on a rate-limited API backend
```

More scenarios (Postgres pool, filesystem, HTTP rate limit, adaptive shift, custom classifier)
live in [`examples/`](examples/).

---

## Documentation

The full documentation set is in [`docs/`](docs/README.md): overview, architecture, data plane,
control plane, backends/workload, experiments & gates, theory, configuration, roadmap, glossary.
The deep reference is the four-volume [**Research Handbook**](handbook/README.md).

---

## Citation

If you use MCP-QoS in your research, please cite it (see [`CITATION.cff`](CITATION.cff)):

```bibtex
@software{mcpqos2026,
  title  = {MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework
            for Model Context Protocol Tool Serving},
  author = {Sudharsanselvaraj},
  year   = {2026},
  url    = {https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures}
}
```

---

## Reproducibility

Every data figure and table is regenerated from saved measurements by a single pipeline
(`make figures`, `make stats`, `make paper`) — no hand-entered numbers. Each experiment has a
scripted harness (`scripts/run_e*.sh`) that records raw per-call latencies and a per-interval
controller decision log to `results/`. Statistics are non-parametric throughout (bootstrap,
Wilson, Mann–Whitney, Cliff's δ; Student-t over repeated runs).

---

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for dev setup, the repository
map, ground rules (never fabricate data; warm-up stays excluded; verify with the gates), and the
PR checklist. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Security reports:
[SECURITY.md](SECURITY.md). Where we're headed: [ROADMAP.md](ROADMAP.md).

---

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

Built on the Model Context Protocol and its official reference servers, FastAPI/uvicorn, SimPy,
and the queueing-theory and datacenter-QoS literature that MCP-QoS stands on (see the paper's
related work). MCP-QoS is a research artifact; results are honest about their scope.
