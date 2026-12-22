# MCP-QoS Documentation

Full technical documentation for **MCP-QoS** — an adaptive QoS runtime, capacity-identification framework, and semantic backpressure system for Model Context Protocol (MCP) tool serving under multi-agent load.

- If you are new to the project, start with [01 — Overview](01-overview.md).
- To spin up the testbed in five minutes, see [03 — Getting Started](03-getting-started.md).
- To review experimental protocols and pre-registrations, see [17 — Pilot Design](17-phase3-pilot-design.md) and [20 — Study C Protocol](20-study-c-protocol.md).

---

## Documentation Index

### Core Architecture & Engineering
| # | Document | Scope & Contents |
|:---:|---|---|
| **01** | [Overview](01-overview.md) | Problem formulation, latency cliff, core contributions, and research positioning |
| **02** | [Architecture](02-architecture.md) | System topology, data plane vs. control plane, JSON-RPC request flow, repo layout |
| **03** | [Getting Started](03-getting-started.md) | Prerequisites, local testbed setup, CLI commands, Makefile targets, verification |
| **04** | [Data Plane](04-data-plane.md) | Payload-semantic classifier, latency decomposer, virtual-time WFQ/SFQ scheduler, `/control` API |
| **05** | [Control Plane](05-control-plane.md) | Online telemetry estimator, active capacity probe state machine, optimizer, receding-horizon QPC loop |
| **06** | [Backends & Workload](06-backends-and-workload.md) | Reference MCP servers, PostgreSQL connection pool, rate-limited API stub, agent workload profiles |
| **09** | [Configuration](09-configuration.md) | Comprehensive reference for environment variables, network ports, and controller tunables |
| **13** | [Research Laboratory](13-research-lab.md) | React-based control dashboard, Digital Twin visualizer, and live telemetry inspector |
| **15** | [Trust & Security](15-trust-and-security.md) | Tool poisoning scanning, per-call risk analysis, tool pinning, policy gates, and trust scorecards |
| **—** | [CLI Reference](cli-reference.md) | Every `mcp-qos` command and option |
| **—** | [HTTP API](http-api.md) | `/mcp`, `/healthz` and `/control/*` routes, headers and authentication |
| **—** | [Deployment](deployment.md) | pip, Docker and Docker Compose, and every `MCPQOS_*` environment variable |
| **—** | [FAQ](faq.md) | Short answers on design, evaluation and operations |
| **—** | [ADR-001](architecture/ADR-001-product-research-separation.md) | Product/research separation plan, `mcpqos` namespace, and security/console stages |
| **—** | [Console Design Spec](ui/DESIGN_SPEC.md) | Product console tokens, components, layout, and data rules |
| **—** | [Release Test Report](release/TEST_REPORT.md) | Verified unit/integration, packaging, wheel, and console checks |
| **—** | [Glossary](glossary.md) | Formal definitions: WFQ, MVA, saturation knee, effect classes, and tier definitions |

### Theory, Simulation & Infrastructure Evaluation
| # | Document | Scope & Contents |
|:---:|---|---|
| **07** | [Experiments & Gates](07-experiments-and-gates.md) | Benchmark harnesses E1–E15, reproduction commands, multi-rep statistics, validation gates |
| **08** | [Theory & Models](08-theory-and-models.md) | Closed queueing network model (MVA), saturation knee derivation, water-fill placement math |
| **10** | [Roadmap](10-roadmap.md) | Project roadmap, research milestones, engineering objectives, and non-goals |
| **11** | [Simulator](11-simulator.md) | SimPy discrete-event digital twin: calibration, testbed validation (5.5% MAPE), scale sweeps |
| **12** | [Learning Under Shift](12-learning-under-shift.md) | Dynamic adaptation and change-point detection under mid-run backend capacity shifts |
| **14** | [Related Work](14-related-work.md) | Prior art comparison (HiveMind, CONCUR, Schroeder et al., Netflix, Envoy) and novelty boundary |

### Research Protocols & Manuscripts
| # | Document | Scope & Contents |
|:---:|---|---|
| **16** | [Novelty Audit](16-novelty-audit.md) | Systematic literature sweeps, arXiv query manifests, and feature matrix comparisons |
| **17** | [Pilot Design (Studies A & B)](17-phase3-pilot-design.md) | Pre-registered protocols for Study A (agent signal matrix) and Study B (closed-loop herding pilot) |
| **18** | [Manuscript Specification](18-unified-manuscript-spec.md) | Architecture specification for unifying infrastructure and behavioral findings |
| **19** | [Execution Audit](19-execution-audit.md) | Methodological audit ledger, denominator reconciliations, and live execution checkpoints |
| **20** | [Study C Protocol](20-study-c-protocol.md) | Pre-registered $3 \times 2$ factorial evaluation specification (frozen prior to data collection) |
| **21** | [E16 Identification Pilot](21-model-based-tier-aware-identification-pilot.md) | Pre-registered (frozen 2026-10-28, prior to data collection) protocol for model-based, tier-aware capacity identification versus bisection and static/adaptive baselines |
| **22** | [E17 Protocol and Results](22-e17-identifier-weights.md) | Separates the capacity identifier from the tier weights |
| **23** | [E19 Protocol and Results](23-e19-recorded-agents-under-qos.md) | Recorded Qwen3 8B agents under six policies |
| **24** | [E20 Protocol and Results](24-e20-durations-and-production-limiter.md) | Netflix's published limiter against the guarded probe, five-minute runs |
| **25** | [E21 Protocol and Results](25-e21-guarded-probe.md) | Guarded probe on recorded Qwen3 8B agents |

---

## Project Status

1. **Infrastructure Systems (E1–E15):** Complete and validated across physical PostgreSQL pools and API backends with five-repetition confidence intervals.
2. **Behavioral Matrix (Study A):** Complete across 6 configurations (4,800 decisions, 0 invalid). Both conditional and unconditional denominators documented.
3. **Closed-Loop Dynamics (Study B):** Exploratory milestone complete and stopped (4 runs: 1 × B1, 3 × B2; 4,800 decisions; arm B3 not executed). GO-2 not evaluated (B1 null check failed), GO-3 failed; see [19 — Execution Audit](19-execution-audit.md) §6.
4. **Coupled Interaction (Study C):** Protocol frozen in [20 — Study C Protocol](20-study-c-protocol.md). Sample size to be parameterized by Study B empirical variance.
