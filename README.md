<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-white.png">
  <img src="assets/logo-black.png" alt="MCP-QoS" width="120"/>
</picture>

# MCP-QoS

**Keep interactive agents fast when many agents share one backend.**

A QoS gateway for [Model Context Protocol](https://modelcontextprotocol.io) tool servers. It reads each
`tools/call`, schedules by tier, and finds every backend's real capacity online by probing, with no
pool size to configure.

[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![CI](https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-493%20passing-success)](tests/)
[![Status](https://img.shields.io/badge/status-research%20artifact-orange)](#status-and-honest-scope)
[![PyPI](https://img.shields.io/badge/pypi-not%20yet%20published-lightgrey)](ROADMAP.md)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Results](#results) ·
[Agents in the loop](#agents-in-the-loop-preliminary) · [Docs](#documentation) · [Cite](#citation)

</div>

---

## The problem

Many agents drive the **same** MCP servers, and those servers sit in front of the **same bounded
backend**: a PostgreSQL pool, a rate-limited API, a filesystem. Below the backend's capacity, latency
is flat. Above it, requests queue **inside the backend**, where no gateway can see or reorder them,
and a human waiting in an IDE sits behind a background crawl.

We measured the cliff directly: interactive p99 goes from **12 ms with 1 agent to 1.45 s with 64
agents** on a pool of 8.

|  | Interactive p99 | SLO compliance |
|---|--:|--:|
| No QoS (FIFO) | 1,170 ms | 41% |
| **MCP-QoS** | **86 ms** | **100%** |

<sub>E7 cliff regime, pool = 8, interactive SLO p99 ≤ 150 ms. Mean of 5 randomized-order reps
([`results/tables/reps_e7.md`](results/tables/reps_e7.md)).</sub>

## Quick start

MCP-QoS is not on PyPI yet, so install from source:

```bash
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures
make venv && pip install -e .     # installs the `mcpqos` CLI

mcpqos doctor                     # check Python, deps, free ports
mcpqos serve                      # reference server + proxy + controller -> http://127.0.0.1:8010/mcp
```

Point any MCP client at that endpoint. The proxy speaks the full MCP handshake:

```bash
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp
```

<details>
<summary><b>Docker, and reproducing the headline result</b></summary>

```bash
cp .env.example .env              # once: set POSTGRES_PASSWORD
docker compose up                 # runtime + Postgres -> http://localhost:8010/mcp (this machine only)

mcpqos benchmark smoke            # Gate G0: end-to-end round trip
make pg-local && make e7          # controller vs static caps (needs local Postgres)
mcpqos benchmark e15            # blind capacity identification on a rate-limited API
mcpqos lab                        # Research Lab UI -> http://127.0.0.1:8100
```

</details>

## How it works

```mermaid
flowchart LR
  A["Agents<br/>interactive / batch / background"] -->|"tools/call + X-Agent-Tier"| C1
  subgraph GW["MCP-QoS gateway (data plane)"]
    C1["Classifier<br/>tier, backend, read/write"] --> Q["Weighted-fair queue<br/>SFQ per backend"] --> G["Admission gates<br/>one cap per backend"]
  end
  G --> B[("Postgres pool<br/>rate-limited API<br/>filesystem")]
  K["QPC controller<br/>estimate, probe, place"] -.->|"reads /control/state"| GW
  K -.->|"sets caps + weights"| GW
```

1. **Classify.** The gateway decodes the JSON-RPC `tools/call` and labels it by tier, target backend and
   effect (read / write). An opaque L4/L7 proxy cannot do this.
2. **Queue where you can reorder.** Per-backend admission gates move contention out of the backend's
   opaque FIFO and into the gateway's weighted-fair queue, so interactive calls overtake background ones.
3. **Find the cap online.** The **QoS Placement Controller (QPC)** steps a backend's admission cap down
   while it is saturated and watches throughput. The cap just above where throughput falls is the knee.
   A sustained throughput shift triggers a re-probe.

Architecture, request lifecycle and probe state machine diagrams are in [`assets/`](assets/) and
[docs/02](docs/02-architecture.md).

**Also in the box**

- **Calibrated digital twin** (SimPy): 5.5% MAPE against the physical testbed, for scale sweeps to 2,000 agents.
- **Queueing model**: exact load-dependent MVA, 7.4% MAPE on response time.
- **Dual-era MCP**: serves both the 2026-07-28 stateless protocol and legacy `initialize` clients.
- **Research Lab**: React + FastAPI cockpit with a live digital twin, trace explorer and workflow editor.
- **Trust layer** (opt-in, `TRUST_ENABLED=1`): tool-poisoning scan, per-call risk score, rug-pull pinning,
  A-F scorecard. See [docs/15](docs/15-trust-and-security.md) for what it does and does not catch.

## Results

All numbers are mean ± 95% Student-t CI over 5 repetitions unless marked otherwise. Tables regenerate from
`results/` with `make paper`.

**Controller vs static caps (E7).** Interactive p99 and SLO compliance (SLO: p99 ≤ 150 ms at 99%).

| Policy | Cliff (pool = 8) | Mismatch (pool = 1) |
|---|--:|--:|
| Baseline (FIFO) | 1,170 ms, 41% | 1,790 ms, 28% |
| Static cap = 8 (the "natural" choice) | 99 ms, 99.9% | **194 ms, 92.3% (fails)** |
| Static cap = 4 | 88 ms, 100% | 129 ms, 99.8% |
| **QPC (no capacity given)** | **86 ms, 100%** | **73 ms, 100%** |

The natural static choice, cap = pool size, breaks when the backend's real concurrency differs from it.
QPC holds the SLO in both regimes without being told the capacity. A conservative static cap of 4 also
passes, so the claim is *adaptation without foreknowledge*, not that QPC beats every static configuration.

**Capacity shift mid-run (E9).** Post-shift compliance: static **6.5% ± 3.5**, QPC **99.6% ± 0.4**.

**Blind capacity identification.** The controller is never told the true limit.

| Backend | True limit | Probe settles at | Interactive SLO |
|---|--:|--:|--|
| Real `@modelcontextprotocol/server-postgres` (RQ7) | 10 | 8 | 100% |
| Rate-limited HTTP API (E15) | 6 | 8 | 100% |

The probe is accurate to within one coarse step, not exact: it undershoots in one case and overshoots in the
other. The 4x descent step is a known limitation (see [docs/12](docs/12-learning-under-shift.md)).

<details>
<summary><b>Validation gates</b></summary>

| Gate | Criterion | Status |
|---|---|:--:|
| G0 | Stateless round trip, trace written | pass |
| G1 | Reproduce the degradation cliff | partial: cliff shown, multi-implementation sweep pending |
| G2 | Proxy overhead p99 < 5 ms | pass (0.35 ms) |
| G3 | Queueing-model MAPE ≤ 20% | pass (7.4%) |
| G4 | Controller ≥ best static in ≥ 1 regime | pass |
| G5 | Simulator MAPE ≤ 20% | pass (5.5%) |
| G6 | Holds SLO under a capacity shift where static fails | pass |
| G7 | Multi-rep statistics and write-up | in progress |

</details>

## Agents in the loop (preliminary)

Classic congestion control assumes endpoints react to delay. LLM agents may not. A pre-registered pilot asks
what agents respond to, using two substitutable tools (a congested authoritative one and a staler replica):

| Model | Framing | Effect of a textual "busy" notice | Effect of 13x real latency |
|---|---|--:|--:|
| `qwen3:8b` | qualitative | −64.5 pp [−84.5, −44.5] | +0.0 pp |
| `qwen3:8b` | 1,000 ms timeout stated | −60.0 pp [−80.0, −40.0] | −0.5 pp |
| `llama3.1:8b` | qualitative | −37.5 pp [−49.5, −25.0] | −0.0 pp [−3.0, +3.0] |
| `llama3.1:8b` | latency penalty stated | −47.0 pp [−59.0, −35.0] | −1.5 pp [−5.0, +2.0] |

<sub>Percentage-point change in use of the signaled tool. Subset of the 2×3 matrix in
[`results/pilot/study_a_matrix_analysis.md`](results/pilot/study_a_matrix_analysis.md); 20 agents × 4 cells ×
10 decisions per configuration.</sub>

**What this supports:** in these two 8B models, explicit text moved tool choice and the tested latency change
barely did. **What it does not:** it is 20 agents per configuration making sequential decisions, not a closed
loop, and it says nothing about larger or frontier models. Closed-loop herding and utility (Stage B) and the
controller-by-feedback comparison (Study C) are implemented or specified but have **no results in this
snapshot**. Protocol: [docs/17](docs/17-phase3-pilot-design.md).

## Status and honest scope

This is a research artifact behind an in-progress systems paper, **not a hardened production gateway**.

| Solid | Preliminary | Not done |
|---|---|---|
| Data plane, scheduler, QPC, MVA model, twin | Agent response to congestion text (2 models) | Stage B closed-loop results |
| E1–E15 on real Postgres and real MCP servers | Delay-stability model for text feedback | Head-to-head vs HiveMind / Envoy-style limiters |
| 493 tests, scripted gates, regenerated tables | Hint mechanism (designed, not evaluated) | Real agent traces; multi-node deployment |

Known limitations: results come from a synthetic closed-loop load generator on one machine; the interactive
tier label is trusted; the probe uses a coarse step. Novelty is scoped to a precise delta against HiveMind,
CONCUR and adaptive-concurrency limiters, laid out in [docs/14](docs/14-related-work.md) and
[docs/16](docs/16-novelty-audit.md). WFQ, admission control and MVA are established building blocks and are not
claimed as new.

## Repository layout

```
dataplane/      proxy: classifier, SFQ scheduler, admission gates, latency decomposer
control/        QPC loop: estimator, capacity probe, MVA model, placement optimizer
trust/          opt-in poisoning scan, risk score, pinning, scorecard
simulator/      calibrated SimPy digital twin
backends/       rate-limited API stub, Postgres schema, stdio<->HTTP bridge for real MCP servers
experiments/    one harness per experiment (index: experiments/README.md), pilot/ (agent behavior studies)
results/        measured data, one folder per experiment (index: results/README.md)
analysis/       figures, statistics and tables, built from results/
lab/            Research Lab (FastAPI + React)
docs/ handbook/ design docs and a ~70-page handbook
```

## Documentation

| | |
|---|---|
| [Overview](docs/01-overview.md) · [Architecture](docs/02-architecture.md) · [Getting started](docs/03-getting-started.md) | Problem, design, setup, every `make` target |
| [Data plane](docs/04-data-plane.md) · [Control plane](docs/05-control-plane.md) · [Theory](docs/08-theory-and-models.md) | Classifier, scheduling, QPC, queueing model |
| [Experiments & gates](docs/07-experiments-and-gates.md) · [Configuration](docs/09-configuration.md) | Every driver command, result and tunable |
| [Experiment index](experiments/README.md) · [Results index](results/README.md) | Question, command and data of every experiment |
| [Related work](docs/14-related-work.md) · [Novelty audit](docs/16-novelty-audit.md) · [Pilot design](docs/17-phase3-pilot-design.md) | Prior art, claims, pre-registration |
| [Research Handbook](handbook/README.md) | Four volumes, built with `make handbook` |

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: the ground rules include
never fabricating data, excluding warm-up, and checking changes against the gates. Run the suite with
`make test`. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md); security reports go to
[SECURITY.md](SECURITY.md).

## Citation

```bibtex
@software{mcpqos2026,
  title  = {MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework
            for Model Context Protocol Tool Serving},
  author = {Sudharsanselvaraj},
  year   = {2026},
  url    = {https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures}
}
```

Machine-readable metadata is in [`CITATION.cff`](CITATION.cff).

## License

MIT. See [LICENSE](LICENSE).

## Acknowledgements

Built on the Model Context Protocol and its reference servers, FastAPI, SimPy, and the queueing and
datacenter-QoS literature it stands on (Parekh-Gallager, Reiser-Lavenberg, Aequitas).
