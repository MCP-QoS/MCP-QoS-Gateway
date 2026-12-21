# MCP-QoS — Developer & Coding-Agent Reference (CLAUDE.md)

This document provides actionable instructions, verified commands, code conventions, and research-integrity requirements for developers and AI coding agents working on MCP-QoS.

---

## 1. Project Overview & Architecture

**MCP-QoS** is an adaptive QoS control plane and runtime for the Model Context Protocol (MCP) tool-serving layer. When multiple concurrent agents share bounded backends (e.g., PostgreSQL connection pools or rate-limited APIs), naive FIFO forwarding causes queueing inside opaque backends, resulting in severe tail latency degradation.

### Key Architecture Subsystems:
- **Data Plane (`dataplane/`):** Decodes JSON-RPC `tools/call`, classifies requests by tier (`interactive`, `batch`, `background`), applies virtual-time Fair Queuing (WFQ/SFQ), and manages per-backend admission gates.
- **Control Plane (`control/`):** Receding-horizon QoS Placement Controller (QPC) that performs online telemetry estimation (`estimator.py`), active capacity knee probing (`qpc_controller.py`), and closed queueing-network modeling (`qnetwork_model.py` via MVA).
- **Trust & Security (`trust/`):** Tool poisoning detection, per-call risk scoring, rug-pull pinning, and policy gates.
- **Digital Twin Simulator (`simulator/`):** Calibrated SimPy discrete-event twin for large-scale sweeps.
- **Behavioral & Closed-Loop Pilot (`experiments/pilot/`):** Stage A prompt/model sensitivity matrix and Stage B closed-loop herding evaluation.

---

## 2. Essential Repository Structure

```
├── dataplane/          # Proxy, classifier, WFQ/SFQ scheduler, admission gates, decomposer
├── control/            # QPC controller, online estimator, optimizer, MVA queueing model
├── trust/              # Tool security scanning, risk scoring, pinning, safety gates
├── simulator/          # Calibrated SimPy digital twin (des_model, calibration, sweeps)
├── backends/           # PostgreSQL schemas, rate-limited API stubs, stdio<->HTTP bridge
├── mcp_servers/        # Stateless reference server, bridge integration
├── cli/                # mcpqos CLI implementation (doctor, serve, benchmark, lab)
├── experiments/        # E1–E15 evaluation harnesses, multi-rep runners (repeat.py)
│   └── pilot/          # Stage A (prompt/model matrix) & Stage B (closed-loop herding)
├── analysis/           # Paper figures and tables generation (report.py, stats.py)
├── results/            # Measured data, one folder per experiment (index: results/README.md)
│   ├── tables/         # Generated evaluation tables
│   └── figures/        # Generated figures (not versioned)
├── paper/              # LaTeX manuscripts: local only, ignored by git
├── docs/               # Technical documentation (01–15) and research protocols (16–20)
├── handbook/           # Comprehensive Research Handbook (~70 pages, 4 volumes)
├── tests/              # Pytest test suite (493 unit and integration tests)
└── scripts/            # Stack orchestrators, gate drivers, benchmark runners
```

---

## 3. Verified Development & Operational Commands

Always execute commands with `PYTHONPATH="$PWD"` or from the project root.

### Environment & Test Suite
```bash
# Verify environment and dependencies
mcpqos doctor

# Run full project test suite (493 tests)
python3 -m pytest tests/ -q

# Run fast pilot unit tests (60 tests)
python3 -m pytest tests/test_pilot.py -q
```

### Serving & Local Testbed
```bash
# Start integrated runtime (server on 8001, proxy on 8000, QPC controller)
mcpqos serve

# Run proxy with custom ports
python3 -m uvicorn dataplane.proxy:app --host 127.0.0.1 --port 8010

# Launch background Postgres for testing
make pg-local
make pg-local-down
```

### Reproducible Paper & Statistics
```bash
# Regenerate evaluation statistics table (results/tables/evaluation.md)
python3 -m analysis.report

# Regenerate all figures from saved results/
python3 -m analysis.figures

# Run full multi-rep aggregation
python3 -m experiments.repeat --exp e7 --aggregate-only

# Compile working manuscript (requires tectonic)
tectonic paper/tex/main_sb.tex
```

---

## 4. Code Quality & Formatting Conventions

- **Python Version:** Target Python 3.11+.
- **Type Annotations:** Use modern typing (`list[str]`, `dict[str, Any]`, `X | None`, `from __future__ import annotations`).
- **Style & Linting:** Formatting and linting are governed by `ruff`. Avoid ad-hoc formatting or wild imports.
- **Preserve Comments:** Preserve existing docstrings, algorithmic explanations, and mathematical comments.

---

## 5. Research Integrity & Scientific Rules

As a maintainer or agent operating in this repository, you must adhere to the following strict scientific guidelines:

### A. Protection of Running Experiments & Checkpoints
- **Never terminate running experiment processes** without explicit confirmation (e.g., Study B `task-1181`, PID 1877).
- **Never delete or overwrite active logs** (`trace_*.jsonl`, `stage_b_rep*.jsonl`) or checkpoint files.
- **Do not modify files during an active execution** that the running harness imports or depends on (e.g. `experiments/pilot/*`).

### B. Inviolability of Raw Data & Checksums
- **Never edit raw experimental CSV/JSONL records** or generated result metadata in `results/` to force numbers to agree.
- Checksums recorded in `results/pilot/study_a_manifest.sha256` must reflect authentic, unaltered output.
- If documentation conflicts with recorded data, document and reconcile the discrepancy; do not mutate raw measurements.

### C. Inviolability of Frozen Protocols
- Protocols in `docs/17-phase3-pilot-design.md` and `docs/20-study-c-protocol.md` are frozen prior to execution.
- Never alter hypotheses, analysis rules, thresholds, or exclusions retroactively to match observed experimental data. Document modifications as formal, numbered amendments.

### D. Dual-Window Reporting for Online Controllers
- When reporting results for online controllers (QPC, Adaptive Limiter), **always transparently distinguish steady-state post-warmup metrics from full-run unmasked metrics**:
  - **Steady-State ($t \ge 18.0\,\text{s}$):** Evaluates steady-state control quality once capacity is discovered (QPC achieves lowest tail: 86 ms in cliff, 73 ms in mismatch).
  - **Full Run ($0 \le t \le 44.0\,\text{s}$):** Evaluates the startup convergence transient (online controllers pay an initial probing penalty ~365–383 ms before settling, whereas static caps with foreknowledge carry zero startup delay).

### E. Denominator Accuracy in Behavioral Studies
- Always state the denominator when reporting behavioral proportions:
  - In Study A Cell A3: Waiting rate is **$83.6\%$** conditional on the primary tool being flagged busy ($92/110$), and **$46.0\%$** across all cell decisions ($92/200$).

### F. Interaction Claims as Hypotheses
- The controller $\times$ feedback interaction ($\Delta_{\mathrm{interaction}}$) is pre-registered strictly as an **empirical hypothesis**, not an established fact. Never claim a positive joint interaction before Study C is executed and verified across adequate run-level replications.

---

## 6. Pre-Edit Git Inspection Routine

Before making any code or documentation changes:
1. Inspect the working tree: `git status --short`.
2. Inspect active diffs: `git diff`.
3. Verify that `paper/tex/main.tex` remains bit-for-bit pristine.
4. Ensure uncommitted work is understood and preserved before creating branches or edits.

---

## 7. Authoritative Pointers

- **Working Combined Manuscript:** [paper/tex/main_sb.tex](paper/tex/main_sb.tex)
- **Reference Single-Thread Manuscript:** [paper/tex/main.tex](paper/tex/main.tex)
- **Technical Documentation Hub:** [docs/README.md](docs/README.md)
- **Project Roadmap & Milestones:** [docs/10-roadmap.md](docs/10-roadmap.md)
- **Novelty Audit & Prior Art:** [docs/16-novelty-audit.md](docs/16-novelty-audit.md)
- **Pilot Design (Studies A & B):** [docs/17-phase3-pilot-design.md](docs/17-phase3-pilot-design.md)
- **Study C Pre-Registration Protocol:** [docs/20-study-c-protocol.md](docs/20-study-c-protocol.md)
- **Comprehensive Research Handbook:** [handbook/README.md](handbook/README.md)
