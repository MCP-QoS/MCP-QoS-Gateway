<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-white.png">
  <img src="assets/logo-black.png" alt="MCP-QoS" width="130"/>
</picture>

# MCP-QoS

**A QoS runtime and adaptive capacity-identification framework for Model Context Protocol (MCP) tool serving**

*When many agents share a bounded backend, the backend — not the model — is the scarce resource.
MCP-QoS keeps the interactive tier fast under contention by identifying each backend's real
capacity online and placing enforcement where it actually works.*

[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![CI](https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-mkdocs-blue)](docs/README.md)
[![Handbook](https://img.shields.io/badge/handbook-4%20volumes-8A1538)](handbook/README.md)
[![PyPI](https://img.shields.io/badge/pypi-not%20yet%20published-lightgrey)](ROADMAP.md)
[![Artifact](https://img.shields.io/badge/artifact-reproducible-success)](#reproducibility)
[![DOI](https://img.shields.io/badge/DOI-pending-lightgrey)](CITATION.cff)

</div>

---

## What is MCP-QoS?

In a multi-agent deployment, many agents drive the **same** MCP servers, and those servers sit
in front of the **same bounded backend** — a PostgreSQL connection pool, a rate-limited API, a
filesystem. Three MCP server replicas in front of one 8-connection pool don't give you 3× the
database; they give you one pool of 8, contended.

Below that pool's capacity, latency is flat. Above it, requests queue **inside the backend**,
where no proxy can see or reorder them — and a first-come-first-served gateway treats a
latency-critical interactive call exactly like a background crawl that didn't need to be fast.
We measured this **cliff** directly: p99 latency climbs from **12 ms at 1 agent to 1.45 s at
64 agents** on a pool of 8.

MCP-QoS fixes this with two pieces:

1. A **payload-semantic proxy** that reads the typed `tools/call`, classifies it by tier /
   backend / read-write effect — something an opaque L4/L7 gateway cannot do — and enforces
   weighted-fair-queuing plus per-backend admission control.
2. A **QoS Placement Controller (QPC)** that **identifies each backend's effective concurrency
   online by active probing** (no configured pool size, no prior knowledge) and re-places
   enforcement every control interval to hold the interactive SLO as the regime changes.

It ships with a calibrated discrete-event **digital twin**, a real-Postgres and real-MCP-server
evaluation harness, and a React **Research Lab** for watching the controller work.

> **Honest scope.** This is a research artifact behind an in-progress systems paper (targeting
> an ICPE/Middleware-tier venue), not a hardened production gateway. The [Related Work](#related-work--positioning)
> and [Roadmap](ROADMAP.md) sections say plainly what is and isn't proven yet.

---

## Why MCP-QoS

- **It sees the call, not just the bytes.** Classification runs on the decoded JSON-RPC
  `tools/call`, so scheduling decisions use tier, backend, and effect class — not guesses from
  HTTP headers.
- **It doesn't need you to tell it backend capacity.** The QPC discovers the throughput knee by
  probing the admission cap directly, on connection pools *and* rate limits alike.
- **It's validated against real infrastructure**, not just synthetic servers: the unmodified
  official filesystem and PostgreSQL MCP servers, fronted unchanged, with a real local Postgres
  behind them.
- **Every number regenerates.** `make figures`, `make stats`, `make paper` rebuild every figure
  and table from saved `results/` — nothing in the evaluation is hand-typed.
- **It's honest about what's novel and what isn't.** See [Related Work](#related-work--positioning) — the
  agent-QoS space moved fast in 2025–2026, and MCP-QoS scopes its claim to a precise delta
  rather than "first QoS for MCP."

---

## Key features

| | | |
|---|---|---|
| **Semantic classification** | **Adaptive QoS placement** | **Blind capacity identification** |
| Reads the MCP `tools/call` + tier header to classify by tier, backend, and read/write effect — what an opaque L4/L7 proxy cannot do. | A receding-horizon controller re-derives the enforcement config `(enable, weights, caps)` every interval, with hysteresis + dwell for stability. | Discovers a backend's real concurrency by *actively probing* for the admission cap's throughput knee — no configuration, on pools **and** rate limits. |
| **Weighted fair queueing** | **Per-backend admission** | **Digital twin** |
| Start-time fair queueing per backend, tuned so a low-weight flood cannot erase interactive priority. | Relocates contention out of the opaque backend queue into the reorderable proxy queue. | Calibrated SimPy model (Gate G5: MAPE ≤ 20%) for scale sweeps beyond the physical rig. |
| **Real MCP validation** | **Statistical evaluation** | **Reproducible pipeline** |
| Runs in front of the *unmodified* official filesystem + PostgreSQL MCP servers. | Bootstrap / Wilson / Mann–Whitney / Cliff's δ within runs; Student-t across repeated runs. | Every figure and table regenerates from saved data — `make paper`. |

---

## Architecture

<div align="center">
<img src="assets/architecture.svg" alt="MCP-QoS architecture" width="880"/>
</div>

> **Data plane** (payload-semantic proxy): classify → weighted-fair-queue → per-backend admission
> → forward to unmodified MCP servers. **Control plane** (QPC): estimator + capacity probe +
> queueing model + placement optimizer, closed over the data plane via one `/control/config`
> actuator. Telemetry flows up through `/control/state`; configuration flows down. Backends are
> metered, never modified.

### One request, end to end

<div align="center">
<img src="assets/request-lifecycle.svg" alt="Request lifecycle through the MCP-QoS gateway" width="880"/>
</div>

> Every `tools/call` passes the protocol layer (MCP 2026-07-28 stateless requests, or the legacy
> `initialize` path), optional policy and trust checks, the classifier, the tier-weighted queue and
> the per-backend admission gate before it is forwarded. Both protocol eras share one hot path, and
> the opt-in Tasks extension reuses it unchanged.

### How the controller finds a backend's capacity

<div align="center">
<img src="assets/qpc-capacity-probe.svg" alt="QPC capacity probe and state machine" width="880"/>
</div>

> The backend's real concurrency is never given to the controller. While the backend is saturated,
> the probe steps the admission cap down and watches throughput: it stays flat while the cap is at
> or above the real capacity and drops below it, so the smallest lossless cap is the capacity. A
> lasting throughput shift triggers a re-probe.

### Agents in the loop (Phase 3 pilot)

<div align="center">
<img src="assets/pilot-feedback-loop.svg" alt="Phase 3 pilot: LLM agents receiving gateway congestion signals" width="880"/>
</div>

> A pre-registered pilot (branch `phase3-pilot`, `docs/17-phase3-pilot-design.md`) tests whether
> real LLM planners change their tool choices when the gateway reports congestion (Stage A: yes,
> −64.5 pp) and whether a shared signal synchronizes them in a closed loop (Stage B: pending).

### What is real in the testbed

<div align="center">
<img src="assets/testbed-real-vs-synthetic.svg" alt="Testbed components, real versus synthetic" width="880"/>
</div>

> Latency and contention are measured on real processes (a real Postgres, real MCP servers in
> E11/E12, the real gateway), but workloads are synthetic and everything runs on one machine.
> The QPC results come from a load generator, not from live agents.

---

## Quick start

MCP-QoS isn't on PyPI yet — the release workflow is wired up (see
[`.github/workflows/release.yml`](.github/workflows/release.yml)) but hasn't been triggered, so
`pip install mcp-qos` will 404 until a tagged release ships (tracked in
[ROADMAP.md](ROADMAP.md)). Install from source for now:

```bash
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures
make venv                                 # creates .venv, installs requirements.txt
pip install -e .                          # installs the `mcpqos` console CLI
```

Check your environment, then bring the runtime up:

```bash
mcpqos doctor              # environment check (Python, deps, free ports, optional tools)
mcpqos serve               # reference server + proxy + controller -> http://127.0.0.1:8010/mcp
```

Point your agents' MCP client at that endpoint — the proxy speaks the full MCP handshake, so
a real client (Claude Code, Cursor, Claude Desktop via `mcp-remote`) connects directly:

```bash
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp
```

The proxy classifies, schedules, and admits every `tools/call` while the controller
identifies backend capacity and adapts online.

### Trust & security (opt-in)

The same payload-semantic choke point can also *judge* calls, not just schedule them. Turn on
the trust layer to scan advertised tools for **poisoning / prompt-injection**, score each call
for **risk** (destructive ops, secrets in arguments, path traversal, SQL-through-a-read-tool),
detect **rug-pulls** (a tool definition silently changing after approval), and enforce a policy
inline:

```bash
TRUST_ENABLED=1 TRUST_MODE=guard mcpqos serve   # guard = block CRITICAL, review HIGH
mcpqos scan http://127.0.0.1:8010/mcp           # A–F trust scorecard for any MCP server
mcpqos scan examples/poisoned_tools.json        # a bundled malicious server → grade F
```

It is fully opt-in (`TRUST_ENABLED=0` by default), so the QoS experiments are unaffected. See
[docs/15 — Trust & Security](docs/15-trust-and-security.md).

Reproduce any result end to end:

```bash
mcpqos benchmark smoke     # Gate G0: end-to-end round trip
mcpqos benchmark e7        # controller vs static caps (the headline result) [needs local Postgres]
mcpqos benchmark e15       # blind capacity ID against a rate-limited API backend
mcpqos lab                 # Research Lab UI -> http://127.0.0.1:8100
```

### With Docker

```bash
docker compose up          # MCP-QoS runtime + Postgres  ->  http://localhost:8010/mcp
# or just the image:
docker build -t mcp-qos . && docker run --rm -p 8010:8010 mcp-qos
```

---

## Results (measured on real backends)

**In front of the unmodified official PostgreSQL MCP server** (E11 — external validity;
batch = 60 background agents; interactive SLO p99 ≤ 150 ms):

| policy | interactive p99 | SLO compliance |
|---|--:|--:|
| baseline (no QoS) | 573 ms | 21% FAIL |
| MCP-QoS (static WFQ + admission) | **72 ms** (≈8× lower) | **100% PASS** |
| MCP-QoS + QPC (identifies the cap online, no hand-tuning) | 123 ms | **100% PASS** |

**Controller vs the best static placement, across two regimes that differ only in real backend
concurrency** (E7 — the headline result; interactive p99, mean of 5 randomized-order reps,
[`paper/tables/reps_e7.md`](paper/tables/reps_e7.md)):

| regime | pool size | static c=8 · static c=4 · QPC | who passes SLO |
|---|--:|--|---|
| **cliff** (static c=8 matches the backend) | 8 | 99 ms · 88 ms · 86 ms | every QoS policy (baseline fails, 41%) |
| **mismatch** (static c=8 is wrong for the backend) | 1 | **194 ms (92.3% ✗)** · 129 ms · **73 ms** | QPC and the conservative static c=4 |

The *natural* static choice — cap = pool size — fails as soon as the backend's real concurrency
differs from it; QPC discovers the cap online and holds the SLO in both regimes without being
told the capacity. A conservative static c=4 also passes here: the claim is adaptation without
foreknowledge, not that QPC beats every static config.

**Adaptation under a mid-run capacity shift** (E9 — Gate G6; interactive SLO p99 ≤ 300 ms @ 95%):

| policy | before the shift | after the shift |
|---|--:|--:|
| static | 98% PASS | **5% FAIL** |
| QPC | 98% PASS | **99% PASS** — re-identifies the new capacity and recovers |

**Blind capacity identification** — told nothing about the backend's real limit:

- Real off-the-shelf `@modelcontextprotocol/server-postgres` (node-pg default pool, **c=10**,
  never disclosed): the QPC's probe settles at **c=8** — a conservative, SLO-safe undershoot
  (E12).
- Rate-limited HTTP API with a hidden concurrency ceiling of **C=6**: the probe recovers it
  without ever seeing the true value (E15).

<div align="center">

| | |
|:---:|:---:|
| <img src="assets/figures/f6_qpc_vs_static.png" width="420"/> | <img src="assets/figures/f_scale_heatmap.png" width="420"/> |
| <sub>**F6** — QPC vs. static placement, interactive SLO (E7)</sub> | <sub>SLO compliance vs. scale, calibrated twin (E8)</sub> |
| <img src="assets/figures/f_latency_box.png" width="420"/> | <img src="assets/figures/f_burst.png" width="420"/> |
| <sub>Interactive latency distribution, mismatch regime</sub> | <sub>Background burst — interactive protection (E14)</sub> |

</div>

> All numbers above are single-run figures from the scripted gates (`scripts/run_e*.sh`), cited
> the way they appear in [`docs/07-experiments-and-gates.md`](docs/07-experiments-and-gates.md)
> and the [Research Handbook](handbook/README.md). Multi-rep, Student-t-CI versions of E7/E9/E12
> exist via `experiments/repeat.py` and `experiments/agg_*.py` — those tables live in
> `paper/tables/reps_*.md` once you run them locally (that directory is gitignored, so it isn't
> in this repo; regenerate it with `python -m experiments.repeat --exp e7 --reps 5`).

---

## Validation gates

<div align="center">

| Gate | Criterion | Status |
|---|---|:--:|
| **G0** | Stateless round-trip + trace written | ✅ PASS |
| **G1** | Reproduce the degradation cliff | ◑ cliff shown; multi-implementation sweep pending |
| **G2** | Proxy overhead < 5 ms p99 | ✅ PASS (0.35 ms) |
| **G3** | Queueing-model error ≤ 20% (MAPE) | ✅ PASS (MAPE 7.4%) |
| **G4** | Controller ≥ best static in ≥1 regime | ✅ PASS |
| **G5** | Simulator error ≤ 20% (MAPE) | ✅ PASS (MAPE 5.5%; DES engine vs analytical MVA: 0.6%) |
| **G6** | Holds SLO under a capacity shift where static fails | ✅ PASS |
| **G7** | Multi-rep statistics + paper write-up | 🟡 in progress |

</div>

**8** research questions (RQ1–RQ8) across **E1–E15** experiments, with figures and tables
regenerated straight from `results/` by `make paper` — no hand-entered numbers. See
[`docs/07-experiments-and-gates.md`](docs/07-experiments-and-gates.md) for every gate's driver
command and full write-up, and [`ROADMAP.md`](ROADMAP.md) for what's left before G7.

> **Note on G3:** earlier drafts of this README and `ROADMAP.md` cited MAPE 2.7% for the
> queueing-model validation; the value used consistently everywhere else in the repo (the
> Handbook, `docs/`, `CLAUDE.md`, `control/README.md`) is **7.4%**. This README now uses 7.4% —
> worth reconciling in `ROADMAP.md` / `RELEASE_NOTES_v1.0.0.md` too.

---

## Repository structure

```
dataplane/      payload-semantic proxy: classifier · WFQ/SFQ scheduler · per-backend admission · latency decomposer
trust/          trust & safety layer: tool-poisoning scan · per-call risk · rug-pull pinning · A–F scorecard · policy gate
control/        control plane: estimator · capacity probe · queueing model (MVA) · placement optimizer · QPC loop
simulator/      calibrated SimPy digital twin: des_model · calibrate · sweeps
experiments/    E1–E15 harnesses + multi-rep runners (repeat.py, agg_*.py)
analysis/       reproducible paper pipeline: figures.py · stats.py · report.py
backends/       api_stub (rate-limited) · postgres schema · mcp_bridge (stdio<->HTTP, real MCP servers)
mcp_servers/    stateless reference MCP server (real backends or simulated latency)
load_generator/ closed-loop generators (one OS process per agent)
benchmarks/     backend-organised benchmark drivers + how to run them
examples/       runnable end-to-end scenarios, one per backend / regime
lab/            Research Lab: FastAPI backend (server.py) + React app (web/)
handbook/       ~70-page Research Handbook (4 volumes) + build script for the PDF
docs/           architecture · control plane · data plane · theory · experiments · roadmap · glossary
scripts/        stack + experiment drivers (run_e7/e9/e11/e12/e15, smoke test, gates)
cli/            the `mcpqos` console CLI (doctor · serve · benchmark · lab)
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
Docker-free local Postgres (`make pg-local`) and the real-MCP-server bridge (`make e11`).

---

## Examples

```bash
# 1. Bring up the stack and drive load through the proxy
make server &                      # stateless reference MCP server
make proxy &                       # MCP-QoS proxy (:8010)
make load                          # closed-loop mixed-tier agents

# 2. Watch the controller identify capacity and adapt (Research Lab)
make lab-build && make lab         # http://127.0.0.1:8100 -> Workflow Studio / Digital Twin

# 3. Reproduce a headline result end-to-end
make e7                            # controller vs static caps, cliff + mismatch regimes
make e15                           # blind capacity ID on a rate-limited API backend
```

More scenarios — Postgres pool, real filesystem + Postgres MCP servers, HTTP rate limit,
adaptive shift, a burst flood, a custom classifier mapping — live in
[`examples/`](examples/README.md) and [`benchmarks/`](benchmarks/README.md).

---

## Documentation

The full documentation set is in [`docs/`](docs/README.md):

| Doc | What's inside |
|---|---|
| [01 — Overview](docs/01-overview.md) | The problem, research questions, contributions, honest novelty position |
| [02 — Architecture](docs/02-architecture.md) | System topology, data plane vs control plane, repo layout |
| [03 — Getting Started](docs/03-getting-started.md) | Install, quick start, every `make` target, troubleshooting |
| [04 — Data Plane](docs/04-data-plane.md) / [05 — Control Plane](docs/05-control-plane.md) | Classifier, WFQ, admission · estimator, queueing model, QPC |
| [06 — Backends & Workload](docs/06-backends-and-workload.md) | Reference server, Postgres, API stub, load generators |
| [07 — Experiments & Gates](docs/07-experiments-and-gates.md) | Every gate, driver command, and current result |
| [08 — Theory & Models](docs/08-theory-and-models.md) | Queueing model, the contention-migration knee, SLO math |
| [09 — Configuration](docs/09-configuration.md) | Every environment variable, port, and tunable |
| [10 — Roadmap](docs/10-roadmap.md), [12 — Learning Under Shift](docs/12-learning-under-shift.md), [13 — Research Lab](docs/13-research-lab.md) | Phase plan · adaptation under shift · the React control center |
| [14 — Related Work](docs/14-related-work.md), [Glossary](docs/glossary.md) | Scoop-check and the defensible novelty delta · terminology |

The deep reference behind all of it is the four-volume [**Research Handbook**](handbook/README.md)
(~70 pages: Foundations → Architecture & Implementation → Evaluation → Lab, Deployment & Future),
built to a PDF with `make handbook`.

---

## Related work & positioning

The concurrent-agent / agent-QoS space moved fast in 2025–2026, so novelty here is a **precise
delta**, not the broad topic. The closest system is **HiveMind** (arXiv:2604.17111) — a
transparent proxy that reactively admits/backpressures concurrent agents on one rate-limited
API. MCP-QoS's defensible delta, laid out in full in
[`docs/14-related-work.md`](docs/14-related-work.md):

1. **Cross-layer QoS placement** — deciding *where* enforcement lives and adapting that choice, not just applying a fixed policy.
2. **Online backend-capacity identification by active probing** — HiveMind and its neighbours (AgentRM, CONCUR) are reactive; MCP-QoS discovers an opaque backend's real concurrency by probing it.
3. **Multiple heterogeneous backends** with per-backend caps (Postgres pool + rate-limited API + filesystem), vs. HiveMind's single rate-limited API.
4. **A calibrated queueing model + discrete-event twin** for the contention-migration knee and scale sweeps beyond the physical rig.
5. **Runtime adaptation under a capacity shift** (E9) — re-identifying capacity when the backend changes mid-run.

WFQ/SFQ scheduling, token-bucket policing, admission control for agent contention, and
load-dependent MVA queueing models are **not** claimed as novel — they're well-established
building blocks this system composes. See [14 — Related Work](docs/14-related-work.md) for the
full neighbourhood, the one-sentence claim, and the head-to-head-vs-HiveMind status.

---

## Citation

If you use MCP-QoS in your research, please cite it (see [`CITATION.cff`](CITATION.cff) for the
up-to-date, machine-readable entry):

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
Wilson, Mann–Whitney, Cliff's δ; Student-t over repeated runs via `experiments/repeat.py`).

---

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for dev setup, the repository
map, ground rules (never fabricate data; warm-up stays excluded; verify against the gates), and
the PR checklist. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Security reports:
[SECURITY.md](SECURITY.md). Where we're headed, and what's still unchecked before v1.0 ships to
PyPI: [ROADMAP.md](ROADMAP.md).

---

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

Built on the Model Context Protocol and its official reference servers, FastAPI/uvicorn, SimPy,
and the queueing-theory and datacenter-QoS literature MCP-QoS stands on (Parekh–Gallager,
Reiser–Lavenberg, Aequitas — see [14 — Related Work](docs/14-related-work.md)). MCP-QoS is a
research artifact; its README and docs try to stay as honest about scope and limitations as the
paper itself has to be.
