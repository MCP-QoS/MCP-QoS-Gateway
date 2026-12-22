<!-- mcp-name: io.github.MCP-QoS/mcp-qos-gateway -->
<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/MCP-QoS/MCP-QoS-Gateway/main/assets/logo-white.png">
  <img src="https://raw.githubusercontent.com/MCP-QoS/MCP-QoS-Gateway/main/assets/logo-black.png" alt="MCP-QoS" width="120"/>
</picture>

# MCP-QoS

**Keep interactive agents fast when many agents share one tool backend.**

A quality-of-service gateway and web console for [Model Context Protocol](https://modelcontextprotocol.io) servers.
It fronts one or more HTTP or stdio MCP servers, queues `tools/call` requests by tier (`interactive`,
`batch`, `background`) in front of each backend, discovers concurrency limits online, and scans tool
definitions for prompt injection and rug-pull drift.

[![CI](https://github.com/MCP-QoS/MCP-QoS-Gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/MCP-QoS/MCP-QoS-Gateway/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0b2%20beta-orange)](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-2026--07--28%20%2B%20legacy-6E56CF)](https://modelcontextprotocol.io)

[Quick start](#quick-start) · [Web console](#web-console) · [Connecting clients & servers](#connecting-clients-and-servers) · [Tiers & admission](#tiers-and-admission-control) · [Trust & security](#trust-and-security) · [Research](#research-and-benchmarks)

</div>

---

## Why

Many agents call the **same** MCP servers, and those servers sit in front of the **same bounded backend**:
a PostgreSQL pool, a rate-limited API, or a local filesystem. Below the backend's limit, latency is flat.
Above it, calls queue **inside the backend**, where no server can reorder them, and a person waiting in an
IDE sits behind a batch agent's backlog.

On a pool of eight, interactive p99 grows from **12 ms with 1 agent to 1.43 s with 64 agents**. MCP-QoS
moves that queue into the gateway, where urgent calls go first.

## Quick start

Requires Python 3.11+. The gateway package (`mcpqos`) installs only FastAPI, Uvicorn, and HTTPX:

```bash
# Install from PyPI (currently a beta; pip picks it up while no final release exists) or run with uvx:
pip install mcp-qos
# or run without installing:
uvx mcp-qos serve

# Or install from a source checkout:
git clone https://github.com/MCP-QoS/MCP-QoS-Gateway.git
cd MCP-QoS-Gateway
pip install .
```

Start the gateway (add `--demo` if you also want the bundled demo server):

```bash
mcp-qos doctor                    # check Python, dependencies and free ports
mcp-qos serve                     # gateway -> http://127.0.0.1:8010/mcp · console -> /ui/
mcp-qos serve --demo              # gateway + bundled reference demo MCP server (:8001)
mcp-qos status                    # health, upstreams, caps and per-tier latency
mcp-qos config                    # effective settings and state-file paths
```

Both `mcp-qos` and `mcpqos` invoke the same CLI.

## Web console

`mcp-qos serve` serves a built-in product console at **`http://127.0.0.1:8010/ui/`** (set `MCPQOS_UI=0`
to turn it off, or `--admin-port 8011` to isolate it on a separate loopback port):

- **Dashboard & Metrics:** live throughput, interactive p95, queued requests, per-tier and per-backend latency.
- **Connected Servers:** add/remove HTTP or stdio MCP servers, inspect A–F trust scorecards, and rescan for tool-definition drift.
- **Agents & Tiers:** view connected clients, set per-agent default tiers or agent→tool overrides, and toggle binding enforcement.
- **Admission Control & Settings:** inspect gate utilisation, override caps/tier weights, toggle QoS scheduling, switch light/dark themes.
- **Live Traces & Diagnostics:** filter/search recent calls (with queue vs. execution breakdown), export JSONL, and run connectivity checks.

## Connecting clients and servers

### Put your own MCP servers behind the gateway

Connect one or more MCP servers behind the gateway (or add them later in `/ui/servers`):

```bash
# Front an HTTP Streamable MCP server
mcp-qos serve --upstream http://localhost:9000/mcp --upstream-name db

# Front a local stdio MCP server (no shell; program must be in MCPQOS_STDIO_ALLOWLIST)
MCPQOS_STDIO_ALLOWLIST=npx mcp-qos serve --upstream-stdio "npx -y @modelcontextprotocol/server-filesystem /tmp" --upstream-name fs
```

Servers connected via CLI flags or the console's **Connected Servers** page persist in `~/.mcpqos/gateway.json`.

### Point an MCP client at the gateway

Point Claude Code, Cursor, or any Streamable-HTTP MCP client at `http://127.0.0.1:8010/mcp` and set `X-Agent-Tier`:

```bash
claude mcp add --transport http mcp-qos http://127.0.0.1:8010/mcp --header "X-Agent-Tier: interactive"
```

Use `interactive` for human-in-the-loop coding assistants, `batch` for scheduled workflows, and `background` for crawlers or indexers.

## Tiers and admission control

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

- **Weighted fair queueing:** when a backend's gate is full, calls wait in a start-time fair queue weighted by tier (default `interactive=8, batch=5, background=1`, configurable in **Settings** or `/control/config`).
- **Online capacity identification (QPC):** on by default in `mcp-qos serve`; lowers each backend's cap while saturated until throughput drops below 65% of the previous level, and re-probes on sustained shifts.
- **Fixed caps:** when you already know the safe concurrency limit of a backend, skip probing for zero warm-up delay:

```bash
mcp-qos serve --no-controller --cap fs=8 --cap postgres=8
```

## Trust and security

Scan any MCP server standalone before connecting it, or audit MCP configs already on your machine:

```bash
mcp-qos scan http://localhost:9000/mcp --fail-under B
mcp-qos agents --scan
```

Enable per-call risk scoring and poisoning quarantine on the gateway with `TRUST_ENABLED=1 TRUST_MODE=guard mcp-qos serve` (`monitor | guard | strict`). See [docs/15](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/15-trust-and-security.md) and [SECURITY.md](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/SECURITY.md).

### Deployment hardening options (opt-in)

By default, loopback traffic works without tokens so local development requires zero setup. For shared or networked deployments:

| Variable / Flag | Default | What it does |
|---|---|---|
| `--admin-port` / `MCPQOS_ADMIN_PORT` | unset | Serve `/control/*`, `/trust/state`, and `/ui/` only on a separate loopback port (`127.0.0.1:<port>`). |
| `MCPQOS_ADMIN_TOKEN` | unset | Bearer token required for remote callers to `/control/*` and `/trust/state`. |
| `MCPQOS_ADMIN_LOOPBACK` | `1` | Set `0` to require `MCPQOS_ADMIN_TOKEN` from loopback callers as well. |
| `MCPQOS_MCP_TOKEN` | unset | Optional bearer token (`Authorization: Bearer …` or `X-MCPQoS-Token`) required on `POST /mcp`. |
| `MCPQOS_AGENT_TOKENS` / `MCPQOS_AGENT_SIGNING_KEY` | unset | Authenticate per-agent identity (`X-Agent-Token`) so agents cannot spoof `X-Agent-Name` or `clientInfo.name`. Mint signed tokens with `mcp-qos token <agent>`. |
| `MCPQOS_STDIO_ALLOWLIST` | unset | Comma-separated programs allowed for stdio upstreams (e.g. `npx,uvx`). Empty refuses stdio upstreams. |
| `MCPQOS_UPSTREAM_ALLOW_PRIVATE` | `0` | `1` allows RFC 1918 / private HTTP upstreams; link-local and cloud metadata addresses are always refused. |
| `MCPQOS_UPSTREAM_DNS_RECHECK` | `1` | Re-validate upstream DNS before HTTP upstream RPCs to block DNS rebinding. |
| `MCPQOS_MAX_RESPONSE_BYTES` | `10485760` | Maximum upstream reply size in bytes (`0` disables). |
| `MCPQOS_UI` | `1` | `0` disables the `/ui/` web console. |

<details>
<summary><b>Docker</b></summary>

```bash
cp .env.example .env              # once: set POSTGRES_PASSWORD
docker compose up                 # gateway + Postgres -> http://localhost:8010/mcp (127.0.0.1 only)
```

Ports are published on `127.0.0.1` only, and the containers run as a non-root user.

</details>

---

## Research and benchmarks

The repository also contains the reproducible research framework (SimPy digital twin, PostgreSQL & API benchmarks E1–E21, recorded Qwen3 8B workloads, analysis scripts, and the separate **Research Lab** UI). These are **not** shipped in the PyPI wheel; install the research environment from a source checkout:

```bash
make venv && pip install -e ".[research]"
mcpqos benchmark smoke            # end-to-end round trip
make pg-local && make e7          # controller against fixed caps (needs local Postgres)
mcpqos lab                        # Research Lab UI -> http://127.0.0.1:8100
```

### Key experimental results (Apple M5, 95% intervals)

| Policy (E7, pool of 8 / 1, 64 agents) | Pool of 8, after search | Pool of 8, whole run | Pool of 1, after search | Pool of 1, whole run |
|---|--:|--:|--:|--:|
| No QoS | 1,170 ms / 41% | 1,125 ms / 43.8% | 1,790 ms / 28% | 1,744 ms / 29.2% |
| Fixed cap 8 | 98 ms / 99.9% | 102 ms / 99.8% | 194 ms / 92.3% | 200 ms / 92.5% |
| Fixed cap 4 | 88 ms / 100% | 88 ms / 100% | 129 ms / 99.8% | 141 ms / 99.3% |
| Latency-gradient limiter | 91 ms / 100% | 332 ms / 96.2% | 136 ms / 99.5% | 277 ms / 93.0% |
| **QPC (online probe)** | **86 ms / 100%** | 371 ms / 95.7% | **73 ms / 100%** | 390 ms / 92.1% |

<sub>Interactive p99 / share of calls within 150 ms. When you know the backend's safe cap, a fixed cap pays zero probing warm-up. Full analysis, caveats, and E17–E21 guarded-probe evaluations: [results index](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/results/README.md), [experiments index](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/experiments/README.md), and [docs/README.md](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/README.md).</sub>

## Repository layout

```text
mcpqos/         shipped package (the only Python package in the PyPI wheel):
  dataplane/      gateway proxy, WFQ scheduler, classifier, admission, security, upstreams
  control/        supported online controller (QPC), estimator, optimizer, MVA model
  trust/          tool-poisoning scanner, risk scorer, pinning, scorecards
  mcp_servers/    stateless reference (demo) MCP server
  ui/             built product console served at /ui/ (source in ui/)
  cli/            mcp-qos / mcpqos CLI
ui/             React 18 + Vite + TypeScript source for the product console
control/        research controllers (guarded probe, probe and QPC variants)
backends/       PostgreSQL schemas, rate-limited API stub, stdio-to-HTTP bridge
simulator/      calibrated SimPy digital twin
experiments/    benchmark harnesses E1–E21 and pilot studies
results/        measured data per experiment with SHA256SUMS
analysis/       statistics, tables, and figure generation
lab/            Research Lab server + UI (kept separate from the product console)
docs/           architecture ADRs, design specs, protocols, and test reports
```

## Documentation

- [Documentation index](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/README.md) · [Architecture (ADR-001)](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/architecture/ADR-001-product-research-separation.md) · [Console design spec](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/ui/DESIGN_SPEC.md) · [Test report](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/release/TEST_REPORT.md)
- [Data plane](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/04-data-plane.md) · [Control plane](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/05-control-plane.md) · [Trust & security](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/15-trust-and-security.md) · [Related work](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/docs/14-related-work.md)

## Contributing & Citation

Issues and pull requests are welcome; see [CONTRIBUTING.md](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/CODE_OF_CONDUCT.md).
Citation metadata is in [`CITATION.cff`](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/CITATION.cff). Licensed under [MIT](https://github.com/MCP-QoS/MCP-QoS-Gateway/blob/main/LICENSE).
