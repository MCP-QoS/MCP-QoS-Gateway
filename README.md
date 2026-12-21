<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-white.png">
  <img src="assets/logo-black.png" alt="MCP-QoS" width="120"/>
</picture>

# MCP-QoS

**Keep interactive agents fast when many agents share one tool backend.**

A quality-of-service gateway for [Model Context Protocol](https://modelcontextprotocol.io) servers.
It reads every `tools/call`, queues calls by tier in front of each backend, and finds the backend's
concurrency limit online by probing, so you do not have to guess the pool size.

[![CI](https://github.com/MCP-QoS/MCP-QoS-Gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/MCP-QoS/MCP-QoS-Gateway/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/release-v0.0.1%20preview-orange)](RELEASE_NOTES_v0.0.1.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-527-success)](tests/)
[![MCP](https://img.shields.io/badge/MCP-2026--07--28%20%2B%20legacy-6E56CF)](https://modelcontextprotocol.io)

[Why](#why) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Results](#results) ·
[Compared with](#how-it-compares) · [When to use it](#when-to-use-it) · [Docs](#documentation) · [Cite](#citation)

</div>

---

## Why

Many agents call the **same** MCP servers, and those servers sit in front of the **same bounded backend**:
a PostgreSQL pool, a rate-limited API, a file system. Below the backend's limit, latency is flat. Above it,
calls queue **inside the backend**, where no gateway can see or reorder them, and a person waiting in an IDE
sits behind a batch agent's backlog.

On a pool of eight, interactive p99 grows from **12 ms with 1 agent to 1.43 s with 64 agents**. MCP-QoS
moves that queue into the gateway, where urgent calls can go first:

| E7, pool of 8, 64 agents | Interactive p99 | Calls within 150 ms |
|---|--:|--:|
| No QoS (first come, first served) | 1,170 ms | 41% |
| **MCP-QoS, after its search (from 18 s)** | **86 ms** | **100%** |
| MCP-QoS, whole run including the search | 371 ms | 95.7% |

<sub>Mean of 5 runs in randomized order. The controller is not told the pool size; its first seconds are
spent finding it, and the last row counts them. Data: [`results/e07`](results/e07),
table: [`results/tables/reps_e7.md`](results/tables/reps_e7.md).</sub>

## Features

- **Drop-in gateway.** An HTTP proxy in front of unmodified MCP servers. Speaks the 2026-07-28 stateless
  protocol and legacy `initialize` clients. Stdio servers are reached through a bundled bridge.
- **Tiers.** `X-Agent-Tier: interactive | batch | background`, with weighted fair queueing (start-time
  fair queueing) per backend and one admission cap per backend.
- **Finds the limit online.** The QoS placement controller (QPC) lowers the cap while the backend is
  saturated and stops where throughput falls. It searches again when capacity changes.
- **Guarded probe (research module).** A second probe, [`control/guarded_probe.py`](control/guarded_probe.py),
  designed for mixed query costs; evaluated in E20 and E21, not yet wired into `mcp-qos serve`.
- **Per-call telemetry.** Time in parsing, in the gateway queue and at the server, for every call.
- **Opt-in trust layer.** Tool-poisoning scan, per-call risk score, rug-pull pinning and an A–F scorecard
  (`TRUST_ENABLED=1`, [docs/15](docs/15-trust-and-security.md)).
- **Models and a twin.** An exact mean-value-analysis model (2.65% mean error on a pool of four) and a
  calibrated SimPy twin (5.5% error) for sweeps up to 2,000 agents.
- **Reproducible.** Every experiment has a harness, raw per-call data and a script that rebuilds its
  figures and tables.

## Quick start

MCP-QoS is not on PyPI yet. Install from source (Python 3.11+). The gateway itself needs only
FastAPI, Uvicorn and HTTPX:

```bash
git clone https://github.com/MCP-QoS/MCP-QoS-Gateway.git
cd MCP-QoS-Gateway
pip install .                     # the gateway: `mcp-qos` command (`mcpqos` also works)

mcp-qos doctor                    # check Python, dependencies and free ports
mcp-qos serve                     # gateway + controller + demo server -> http://127.0.0.1:8010/mcp (console at /ui/)
mcp-qos serve --upstream http://localhost:9000/mcp --upstream-name db   # your own MCP server
mcp-qos status                    # health, upstreams, caps and per-tier latency
mcp-qos config                    # effective settings and state-file paths
```

The gateway serves a web console at `http://127.0.0.1:8010/ui/` for connected servers, agent tier
assignments, admission caps, trust scorecards, live call traces and diagnostics (`MCPQOS_UI=0` turns
it off). With `--upstream` (repeatable) the demo server is not started. A stdio server is started without a
shell and only if its program is listed in `MCPQOS_STDIO_ALLOWLIST`:
`MCPQOS_STDIO_ALLOWLIST=npx mcp-qos serve --upstream-stdio "npx -y <server-package>"`.
For fixed caps instead of the controller: `mcp-qos serve --no-controller --cap fs=8`.

For research (experiments, simulator, figures, Research Lab), use a development install:
`make venv && pip install -e ".[research]"`.

Point any MCP client at the gateway, and tag each agent with its tier:

```bash
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp --header "X-Agent-Tier: interactive"
```

<details>
<summary><b>Docker</b></summary>

```bash
cp .env.example .env              # once: set POSTGRES_PASSWORD
docker compose up                 # gateway + Postgres -> http://localhost:8010/mcp (this machine only)
```

Ports are published on `127.0.0.1` only, and the containers run as a non-root user.

</details>

<details>
<summary><b>Reproduce the experiments</b></summary>

```bash
mcpqos benchmark smoke            # end-to-end round trip
make pg-local && make e7          # controller against fixed caps (needs local Postgres)
mcpqos benchmark e15              # find a hidden limit on a rate-limited API
mcpqos lab                        # Research Lab UI -> http://127.0.0.1:8100
```

`mcpqos benchmark --help` lists the rest. The [experiment index](experiments/README.md) gives the command,
question and data folder of each experiment.

</details>

<details>
<summary><b>Configuration and security</b></summary>

The management API (`/control/*`, `/trust/state`) accepts local callers only, unless you set a token.

| Variable | Default | What it does |
|---|---|---|
| `MCPQOS_ADMIN_TOKEN` | unset | Token for the management API (`Authorization: Bearer …`). Required for remote callers. |
| `MCPQOS_ALLOWED_ORIGINS` | unset | Extra browser origins allowed; localhost origins always are. |
| `MCPQOS_STDIO_ALLOWLIST` | unset | Programs a stdio upstream may start, e.g. `npx,uvx`. Empty: stdio upstreams are refused. |
| `MCPQOS_UPSTREAM_ALLOW_PRIVATE` | `0` | `1` allows HTTP upstreams on private addresses. Metadata and link-local addresses are always refused. |
| `TRUST_ENABLED` | `0` | Turns on the trust layer. |

The tier header must be set by a component you trust: a client that labels its own traffic can claim
priority. Full table: [docs/15](docs/15-trust-and-security.md#configuration). Reporting a vulnerability:
[SECURITY.md](SECURITY.md).

</details>

## How it works

```mermaid
flowchart LR
  A["Agents<br/>interactive / batch / background"] -->|"tools/call + X-Agent-Tier"| C1
  subgraph GW["MCP-QoS gateway"]
    C1["Classify<br/>tier and backend"] --> Q["Fair queue<br/>one per backend"] --> G["Admission gate<br/>one cap per backend"]
  end
  G --> B[("PostgreSQL pool<br/>rate-limited API<br/>file system")]
  K["QPC controller"] -.->|"reads telemetry"| GW
  K -.->|"sets caps"| GW
```

1. **Classify.** Decode the JSON-RPC `tools/call`; read the tier from the header and the backend from a
   table indexed by tool name. A plain L4/L7 proxy cannot do this.
2. **Queue where order can be enforced.** A call is forwarded only while fewer than *cap* calls are in
   flight at its backend. The rest wait in the gateway's fair queue, where interactive calls overtake
   background ones.
3. **Find the cap.** While the backend is saturated, the controller divides the cap by four (32, 8, 2, 1)
   and keeps the last level before throughput falls below 65% of the level above. A lasting change in
   throughput starts a new search.

Diagrams of the architecture, request lifecycle and probe are in [`assets/`](assets/) and
[docs/02](docs/02-architecture.md).

## Results

Mean ± 95% Student-t interval over repetitions, from one laptop (Apple M5). Each online controller is
reported twice: **after its search** and **over the whole run**, because the search costs latency.

**Main comparison (E7).** Interactive p99 / share of calls within 150 ms.

| Policy | Pool of 8, after search | Pool of 8, whole run | Pool of 1, after search | Pool of 1, whole run |
|---|--:|--:|--:|--:|
| No QoS | 1,170 ms / 41% | 1,125 ms / 43.8% | 1,790 ms / 28% | 1,744 ms / 29.2% |
| Fixed cap 8 (the natural guess) | 98 ms / 99.9% | 102 ms / 99.8% | 194 ms / **92.3%** | 200 ms / 92.5% |
| Fixed cap 4 (cautious) | 88 ms / 100% | 88 ms / 100% | 129 ms / 99.8% | 141 ms / 99.3% |
| Latency-gradient limiter | 91 ms / 100% | 332 ms / 96.2% | 136 ms / 99.5% | 277 ms / 93.0% |
| **QPC, not told the pool** | **86 ms / 100%** | 371 ms / 95.7% | **73 ms / 100%** | 390 ms / 92.1% |

When the guess of eight is right, any cap works. When the real limit is one, the guess fails and QPC
finds the limit, but only after a search that costs it the whole-run numbers.

**Identifier or weights? (E17, planned in advance).** At the same tier weights and a true limit of one,
QPC's interactive p99 is **65 ± 33 ms lower** than the gradient limiter's after the search. With a correct
guess, no difference was resolved. On a pool of eight the probe settled too low in 3 of 10 runs, which cost
42% of database throughput.

**Capacity change (E9).** The web service's limit drops from 8 to 2. After a 14 s search, QPC meets the
300 ms target on **99.6%** of interactive calls; a fixed cap of 8 on 6.5%.

**Hidden limits on real MCP servers (E12, E15).** The probe settled at 8 for a hidden pool of 10 and at 8
for a hidden rate limit of 6, in all ten runs: within one grid step, not exact.

**Recorded Qwen3 8B agents (E19 to E21).** Tool calls recorded from a local Qwen3 8B agent, replayed at
160 agents against the unmodified PostgreSQL MCP server (pool of 10). Share of light calls within 150 ms:

| Policy | E21 (after 80 s) | E20 (whole 300 s run) |
|---|--:|--:|
| No QoS | 26.3% | 41.3% |
| Fixed cap 8, tiered | **85.9%** | — |
| Latency-gradient limiter | 81.7% | — |
| QPC | 40.1% | — |
| Netflix `concurrency-limits` 0.5.4 | — | 36.3% |
| **Guarded probe** | 75.3% | **69.3%** |

QPC mistakes mixed query costs for queueing and settles too low; at 80 agents it hurt light calls by 42
points. The guarded probe fixes most of that, but a well-chosen fixed cap is still better.

Full results, with intervals and every caveat: [results index](results/README.md),
[docs/22](docs/22-e17-identifier-weights.md) to [docs/25](docs/25-e21-guarded-probe.md).

## When to use it

- **You know a safe cap:** set it as a fixed cap with tiers. It costs nothing at start-up and was never
  beaten in our tests.
- **You don't know the limit, or it changes:** let the controller find it, if the deployment runs much
  longer than the search (minutes) and throughput is monitored, because a cap that is too low looks
  healthy from the interactive tier.
- **The backend never saturates:** you don't need MCP-QoS. Light agent traffic reached 320 agents without
  overloading a pool of 10.

## How it compares

| Project | What it limits | How the limit is set | MCP-aware |
|---|---|---|:--:|
| [Netflix concurrency-limits](https://github.com/Netflix/concurrency-limits) | Requests per service | Latency gradient | no |
| [Envoy adaptive concurrency](https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/adaptive_concurrency_filter) | Requests per upstream | Latency gradient, periodic minimum-latency probe | no |
| [Uber Cinnamon](https://www.uber.com/blog/cinnamon-auto-tuner-adaptive-concurrency-in-the-wild/) | Requests per service | Latency against a reference | no |
| [Agent Router](https://theagentrouter.ai/) (formerly Envoy AI Gateway) | Routing and limits per tool | Configured | yes |
| [mcp-gateway](https://github.com/HarrisonCN/mcp-gateway) | Tool calls | Gradient limit (v13.8.0) | yes |
| [HiveMind](https://arxiv.org/abs/2604.17111) | Calls to a model API | Additive increase, multiplicative decrease | agents |
| **MCP-QoS** | **Tool calls per backend, by tier** | **Probing for the throughput knee** | **yes** |

Fair queueing, admission control and adaptive limits are established techniques; MCP-QoS does not claim
them. Its contribution is measured evidence on finding the limit online for MCP tool backends: when it
helps, when it settles on a wrong limit, and what the search costs. See
[docs/14](docs/14-related-work.md) and [docs/16](docs/16-novelty-audit.md).

## Status

**v0.0.1 is a research preview, not a hardened production gateway.**

| Works and is tested | Limits | Not done |
|---|---|---|
| Gateway, fair queue, admission gates, QPC | One machine; 3–6 runs per comparison | Multi-node gateways with shared state |
| Unmodified MCP servers via the stdio bridge | Tier header must be trusted | Guarded probe in `mcp-qos serve` |
| Locked-down management API and upstream checks | QPC settles too low on mixed query costs | Capacity increases (only cuts were tested) |
| 527 tests; CI on every pull request | Recorded traffic from one 8B model | Envoy and HiveMind head-to-head |

## Repository layout

```
mcpqos/         the installed package (the only code in the wheel):
  dataplane/      gateway: classifier, fair queue, admission gates, latency breakdown, admin guard
  control/        the supported controller (QPC), estimator, optimizer, queueing model
  trust/          opt-in poisoning scan, risk score, pinning, scorecard
  mcp_servers/    stateless reference (demo) MCP server
  cli/            the mcp-qos command
control/        research controllers: guarded probe, probe and QPC variants
dataplane/ trust/ mcp_servers/ cli/   aliases of the old module names (see docs/architecture/ADR-001)
backends/       rate-limited API stub, Postgres schema, stdio-to-HTTP bridge
simulator/      calibrated SimPy twin
experiments/    one harness per experiment (index: experiments/README.md)
results/        raw data per experiment, with checksums (index: results/README.md)
analysis/       statistics, figures and tables, rebuilt from results/
lab/            the Research Lab (server + React app)
docs/ handbook/ design notes, experiment protocols and a long-form handbook
```

## Documentation

| | |
|---|---|
| [Overview](docs/01-overview.md) · [Architecture](docs/02-architecture.md) · [Getting started](docs/03-getting-started.md) | Problem, design, setup, every `make` target |
| [Data plane](docs/04-data-plane.md) · [Control plane](docs/05-control-plane.md) · [Theory](docs/08-theory-and-models.md) | Classifier, scheduling, QPC, queueing model |
| [Experiments](docs/07-experiments-and-gates.md) · [Configuration](docs/09-configuration.md) · [Trust and security](docs/15-trust-and-security.md) | Commands, tunables, management API |
| [Experiment index](experiments/README.md) · [Results index](results/README.md) | Question, command and data of every experiment |
| [Related work](docs/14-related-work.md) · [Roadmap](docs/10-roadmap.md) · [Glossary](docs/glossary.md) | Prior art, plans, terms |

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: results are never
edited by hand, warm-up is reported separately, and planned experiments change only by a numbered
amendment. Run the tests with `make test`. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

Good first areas: a capacity-increase test, an Envoy baseline, and wiring the guarded probe into
`mcpqos serve`.

## Citation

If you use MCP-QoS in your research, please cite it:

```bibtex
@software{mcpqos2026,
  title   = {MCP-QoS: A QoS Runtime and Adaptive Capacity-Identification Framework
             for Model Context Protocol Tool Serving},
  author  = {Sudharsanselvaraj},
  year    = {2026},
  version = {0.0.1},
  url     = {https://github.com/MCP-QoS/MCP-QoS-Gateway}
}
```

Machine-readable metadata: [`CITATION.cff`](CITATION.cff).

## License

MIT. See [LICENSE](LICENSE).

## Acknowledgements

Built on the Model Context Protocol and its reference servers, FastAPI and SimPy, and on the fair-queueing,
admission-control and queueing-network literature listed in [docs/14](docs/14-related-work.md).
