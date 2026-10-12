<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-white.png">
  <img src="assets/logo-black.png" alt="MCP-QoS" width="130"/>
</picture>

# MCP-QoS

**An Adaptive QoS Runtime, Capacity-Identification Framework, and Semantic Backpressure System for Model Context Protocol (MCP) Tool Serving**

[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![Documentation](https://img.shields.io/badge/docs-technical-blue)](docs/README.md)
[![Handbook](https://img.shields.io/badge/handbook-4%20volumes-8A1538)](handbook/README.md)
[![Tests](https://img.shields.io/badge/tests-296%20passed-brightgreen)](tests/)

</div>

---

## 1. The Problem: The Multi-Agent Latency Cliff

In multi-agent architectures, dozens of concurrent agents frequently share the **same MCP tool servers**, and those servers front the **same bounded backends** (such as PostgreSQL connection pools, rate-limited APIs, or vector databases).

When aggregate concurrency exceeds backend capacity, requests queue **inside the backend**, where traditional L4/L7 gateways cannot observe or prioritize them. Opaque First-Come-First-Served (FCFS) forwarding treats a latency-critical interactive request (e.g., an engineer waiting in Cursor or Claude Code) identically to a high-volume background ingestion batch.

Under saturating load, tail latency degrades into a severe **latency cliff**:
- **Measured baseline ($c=8$ PostgreSQL pool):** Interactive $p^{99}$ latency degrades from **$12\,\text{ms}$ at $N=1$** to **$1,451\,\text{ms}$ at $N=64$**, with $94\%$ of interactive delay attributable to internal backend queueing.

```
[Agent Pool] ---> [Opaque Gateway (FIFO)] ---> [MCP Servers] ---> [Bounded Backend (c=8)]
                       (Cannot see tools)                           (Queueing explodes here!)
```

---

## 2. Core Contributions

MCP-QoS resolves this bottleneck through three coordinated mechanisms:

1. **Payload-Semantic Proxy (`dataplane/`):** Decodes JSON-RPC `tools/call` payloads, classifies requests by tier (`interactive`, `batch`, `background`), manages per-backend admission gates, and enforces Start-time Fair Queuing (SFQ). Contention is relocated out of the opaque backend into the proxy's prioritized queue.
2. **QoS Placement Controller (QPC, `control/`):** An autonomous control loop that discovers the effective concurrency knee of external backends via **active online probing** (requiring no pre-configured pool size) and dynamically optimizes admission limits and queue weights to maximize session SLO attainment.
3. **Calibrated Semantic Backpressure (`experiments/pilot/`):** Translates real-time proxy queue depth and service times into natural-language congestion notices and expected wait hints returned to agents, enabling adaptive client-side tool substitution and deferral.

---

## 3. System Architecture

<div align="center">
<img src="assets/architecture.svg" alt="MCP-QoS architecture" width="880"/>
</div>

The system splits into a high-throughput data path and an autonomous control plane:
- **Data Path:** Decodes typed MCP requests $\to$ Classifies by tier and effect $\to$ Enqueues in per-backend WFQ queues $\to$ Admits up to safe operating cap $c_b$ $\to$ Forwards to unmodified MCP servers.
- **Control Path:** Polls `/control/state` telemetry $\to$ Asymmetric EWMA estimation of service times and arrival rates $\to$ Receding-horizon placement optimizer $\to$ Actuates proxy admission gates and scheduling weights via `/control/config`.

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

## 4. Quick Start & Minimal Working Example

### Installation
```bash
# Clone the repository
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures

# Install dependencies (Python 3.11+ required)
pip install -e .

# Verify environment readiness
mcpqos doctor
```

### Running the Integrated Runtime
Launch the reference MCP server, proxy gateway, and QPC control loop with one command:
```bash
mcpqos serve
```
This exposes the QoS-protected MCP gateway at `http://127.0.0.1:8000/mcp` and the proxy telemetry endpoint at `http://127.0.0.1:8000/control/state`.

### Docker Compose
```bash
# Start runtime and local PostgreSQL cluster
docker compose up -d

# Include Prometheus and Grafana observability
docker compose --profile observability up -d
```

---

## 5. Verified Experimental Results Summary

Every reported metric is generated directly from committed experimental datasets via reproducible scripts (`python3 -m analysis.report`):

### A. Queueing Network Model Validation (E6)
- **Analytical Fit:** Validated against physical PostgreSQL sweeps with think time $Z=0$ and pool $c=4$.
- **Error:** Overall Mean Absolute Percentage Error (MAPE) of **$2.65\%$** across nine observations ($N \in [1, 32]$), with a maximum error of $10.27\%$ precisely at the saturation knee $N^* = c = 4$. (Initial prototype records reported $7.4\%$ in the saturating regime; both comfortably clear Gate G3 $\le 20\%$).

### B. QPC vs. Static & Adaptive Concurrency Control (E7)
Evaluated across five independent repetitions with randomized policy order across two operating regimes:
- **Cliff Regime (Pool $c=8$ matches natural guess):**
  - *Steady-State ($t \ge 18\,\text{s}$):* QPC achieves $86 \pm 12\,\text{ms}$ ($100\%$ compliance), matching tuned Static $c=4$ ($88 \pm 11\,\text{ms}$, $100\%$) and Adaptive Limiter ($91 \pm 18\,\text{ms}$, $100\%$).
- **Mismatch Regime (Pool degraded to $c=1$):**
  - *Steady-State ($t \ge 18\,\text{s}$):* Naive Static $c=8$ **fails** ($194 \pm 20\,\text{ms}$, $92.3\%$ compliance). Adaptive Limiter achieves $136 \pm 15\,\text{ms}$ ($99.5\%$). QPC settles at the bottleneck knee, achieving the lowest interactive tail: **$73 \pm 3\,\text{ms}$** ($100\%$ compliance).
- **Startup Convergence Transient:**
  - *Full Run ($0 \le t \le 44\,\text{s}$):* Online discovery requires 10–15 seconds of active capacity probing, incurring an initial queueing penalty before settling (unmasked $p^{99}$ of $365.7\,\text{ms}$ in cliff and $383.2\,\text{ms}$ in mismatch). In contrast, pre-tuned static caps carry zero startup convergence cost if properly guessed ($c=4$: $88.2\,\text{ms}$ in cliff, $139.5\,\text{ms}$ in mismatch), but fail under capacity shifts. QPC trades a bounded startup convergence window for autonomous tail protection without operator tuning.

### C. Agent Behavioral Response Matrix (Study A)
- **Signal Sensitivity:** Explicit natural-language congestion hints cut selection of the congested tool by $-37.5$ to $-64.5$ percentage points ($p < 0.001$, all bootstrap 95% CIs excluding zero).
- **Physical Latency Insensitivity:** Under tested conditions without explicit deadlines, a $13\times$ increase in physical latency produced near-zero behavioral adaptation ($\Delta_{\mathrm{latency}} \in [-1.5, 0.0]$ pp).
- **Denominator Clarification:** In Cell A3 (`qwen3:8b`, Qualitative P1 framing), deferral occurred in **$83.6\%$** of turns where the authoritative primary tool was signaled busy ($92/110$), and **$46.0\%$** across all turns in the cell ($92/200$).

### D. Current Scientific Status: Study B & Study C
- **Study B (Closed-Loop Pilot):** 9-run exploratory pilot actively running to evaluate synchronization index $H$ and task utility $U$ across independent runs.
- **Study C (Factorial Interaction):** Protocol pre-registered in [docs/20-study-c-protocol.md](docs/20-study-c-protocol.md). The hypothesis $\Delta_{\mathrm{interaction}} > 0$ will be evaluated with run-level replication sizing derived from Study B empirical variance.

---

## 6. Reproducibility & Test Suite

All figures, tables, and verification suites can be executed locally:

```bash
# Run the full test suite (296 tests, 100% passing)
python3 -m pytest tests/ -q

# Regenerate evaluation markdown tables from saved results
python3 -m analysis.report

# Regenerate paper figures
python3 -m analysis.figures

# Run pilot unit tests
python3 -m pytest tests/test_pilot.py -q
```

---

## 7. Documentation & Resources

- **[Technical Documentation Hub](docs/README.md):** Complete guide covering Data Plane, Control Plane, Theory, Simulator, and Configuration.
- **[Research Roadmap & Horizons](docs/10-roadmap.md):** Active project milestones and future engineering goals.
- **[Study C Pre-Registration Protocol](docs/20-study-c-protocol.md):** Frozen experimental design for the controller $\times$ feedback factorial.
- **[Research Handbook](handbook/README.md):** In-depth ~70-page systems reference (4 volumes).
- **[Contributing Guidelines](CONTRIBUTING.md):** Guidelines for code contributions, testing, and pull requests.
- **[Security Policy](SECURITY.md):** Vulnerability disclosure and trust layer specifications.

---

## 8. Citation

If you use MCP-QoS in academic research, please cite:

```bibtex
@article{mcpqos2026,
  author    = {MCP-QoS Project Contributors},
  title     = {Where Should Agent QoS Live? An Adaptive Concurrency and Semantic Backpressure Runtime for Model Context Protocol Tool Serving},
  journal   = {IEEE Transactions on Network and Service Management (under review)},
  year      = {2026}
}
```

---

## 9. License

MCP-QoS is licensed under the [MIT License](LICENSE).
