# MCP-QoS: Architecture

## Introduction
The MCP-QoS repository is organized into distinct logical components separating data enforcement (data plane), closed-loop optimization (control plane), discrete-event simulation (digital twin), and evaluation/verification workloads. This page documents the system's structural topology and maps out the purpose, responsibility, inputs, outputs, and dependencies of every module in the repository.

---

## Purpose
Understanding the structure of the repository is essential for developers, researchers, and administrators who wish to inspect the implementation, reproduce the evaluation, or extend the system. By structuring the codebase into clear domains, MCP-QoS ensures that the data plane remains highly lightweight, the control plane stays decoupled, and experimental harnesses do not contaminate core production logic.

---

## Explanation

The repository contains the following modules:

---

### 1. `dataplane/`
* **Purpose**: Houses the high-throughput request interceptor and scheduler.
* **Responsibility**: Inspects incoming JSON-RPC 2.0 payloads for MCP tools, classifies requests, performs Weighted Fair Queueing (WFQ) and admission gating, decomposes request stage timings, and proxies traffic.
* **Inputs**: JSON-RPC over HTTP (`tools/call`), `X-Agent-Tier` headers, dynamic policies (`qos_enabled`, weights, caps) from the control plane.
* **Outputs**: Serviced tool responses to client agents, high-resolution telemetry traces, and latency decompositions.
* **Dependencies**: `fastapi`, `uvicorn`, `httpx`.

---

### 2. `control/`
* **Purpose**: Coordinates telemetry analysis and computes QoS policies.
* **Responsibility**: Runs the QoS Placement Controller (QPC) daemon, updates online EWMA parameter estimates, runs MVA closed queueing network equations, calculates optimization objectives, and issues controller state updates.
* **Inputs**: Live aggregated metrics via `/control/state` from the proxy.
* **Outputs**: Controller configuration updates via `POST /control/config` to the proxy, logging telemetry files.
* **Dependencies**: `numpy`, `scipy`, `dataplane/` (via REST API).

---

### 3. `trust/`
* **Purpose**: Implements the trust, safety, and security layer for MCP.
* **Responsibility**: Runs security analysis on tool definitions to detect poisoning/injection, analyzes runtime parameters for command injection, detects silent updates (rug-pulls) of tools, and assigns an A–F scorecard grade.
* **Inputs**: Target server URLs, stdio tool execution commands, or static tools lists.
* **Outputs**: Scorecard objects containing grades, scores, findings, and risk metrics.
* **Dependencies**: Internal parsers, local security signature patterns.

---

### 4. `simulator/`
* **Purpose**: Provides a calibrated SimPy digital twin.
* **Responsibility**: Simulates closed-loop multi-agent traffic over virtual queues and servers to evaluate large-scale settings or network behaviors.
* **Inputs**: Calibrated system parameters (mean service times, think times, agent counts, weights).
* **Outputs**: Latency logs, throughput metrics, and SLO attainment percentages.
* **Dependencies**: `simpy`, `numpy`, `matplotlib`.

---

### 5. `backends/`
* **Purpose**: Simulates or provides real bounded resources.
* **Responsibility**: Hosts Postgres database schemas/initializers and the HTTP API rate-limiter stub to simulate concurrency ceilings.
* **Inputs**: Database queries or HTTP REST API calls.
* **Outputs**: Database rows or stubbed mock responses.
* **Dependencies**: `fastapi`, `uvicorn`, `psycopg2`.

---

### 6. `mcp_servers/`
* **Purpose**: Serves as a reference tool runner.
* **Responsibility**: Implements a standard, stateless reference MCP server that processes incoming client tool invocations.
* **Inputs**: JSON-RPC `tools/call`.
* **Outputs**: Tool execution results.
* **Dependencies**: `fastapi`, `uvicorn`, `backends/`.

---

### 7. `load_generator/`
* **Purpose**: Orchestrates multi-agent traffic.
* **Responsibility**: Simulates concurrent agents executing workflows of varying profiles (interactive, batch, background). Contains multi-process runners to prevent event-loop bottlenecks.
* **Inputs**: Workload profile configs, target proxy addresses.
* **Outputs**: Request streams hitting the proxy, benchmark latency logs.
* **Dependencies**: `multiprocessing`, `httpx`.

---

### 8. `cli/`
* **Purpose**: Command-line interface for the package.
* **Responsibility**: Offers a CLI tool (`mcpqos`) to start services, run diagnostic checks (`doctor`), execute benchmark scenarios, or spin up the Lab.
* **Inputs**: CLI shell commands and flags.
* **Outputs**: Terminal logs, service processes.
* **Dependencies**: `argparse`, `shutil`, `sys`.

---

### 9. `experiments/`
* **Purpose**: Stores experimental runner scripts.
* **Responsibility**: Programs and executes E1–E15 experiments (e.g., E7 controller comparison, E9 capacity shifts, E12 blind ID) to validate performance gates.
* **Inputs**: Scenario-specific parameter sweeps.
* **Outputs**: Measurement logs saved under `results/`.
* **Dependencies**: `load_generator/`, `dataplane/`, `control/`, `backends/`.

---

### 10. `analysis/`
* **Purpose**: Performs statistical verification and generates paper figures.
* **Responsibility**: Parses experiment results, computes non-parametric tests (Mann–Whitney U, Cliff's delta), and draws SERIF-style Matplotlib figures.
* **Inputs**: Raw CSV or JSONL logs in `results/`.
* **Outputs**: Rendered PNG/PDF plots in `paper/figures/`, markdown tables in `paper/tables/`.
* **Dependencies**: `numpy`, `scipy`, `matplotlib`.

---

### 11. `benchmarks/`
* **Purpose**: Target-specific performance benchmarking.
* **Responsibility**: Contains instructions and entrypoints to stress-test specific database or API server configurations.
* **Inputs**: Benchmark profiles.
* **Outputs**: Execution metrics.
* **Dependencies**: `cli/`, `load_generator/`.

---

### 12. `deploy/`
* **Purpose**: Containerization and deployment definitions.
* **Responsibility**: Contains Dockerfiles and compose setups.
* **Inputs**: Source files.
* **Outputs**: Docker containers.
* **Dependencies**: Docker environment.

---

### 13. `docs/`
* **Purpose**: Holds design documents.
* **Responsibility**: Original markdown documentation describing architecture, data plane, control plane, configuration, and theory.
* **Inputs**: Documentation source files.
* **Outputs**: Static web documents or MkDocs sites.
* **Dependencies**: `mkdocs` (optional).

---

### 14. `examples/`
* **Purpose**: Demonstrates system features.
* **Responsibility**: Hosts runnable scripts showing how to write custom classifiers, configure basic topologies, or handle simple routing.
* **Inputs**: Example source configurations.
* **Outputs**: Terminal logs.
* **Dependencies**: `dataplane/`, `mcp_servers/`.

---

### 15. `handbook/`
* **Purpose**: Code and concept companion manual.
* **Responsibility**: Renders a ~70-page dense research handbook to PDF formats.
* **Inputs**: Handbook volume files.
* **Outputs**: `MCP-QoS-Handbook.pdf` via WeasyPrint or Pandoc.
* **Dependencies**: `weasyprint`, `markdown`.

---

### 16. `lab/`
* **Purpose**: Code for the React "Research Lab" dashboard.
* **Responsibility**: FastAPI orchestrator backend and React/Vite front-end offering interactive dashboarding, Workflow Studios, and Digital Twin visualization.
* **Inputs**: WebSocket telemetry streams from the gateway.
* **Outputs**: Visual dashboards, REST config updates to the controller.
* **Dependencies**: React 18, React Flow, Vite, Tailwind, ECharts, FastAPI.

---

### 17. `paper/`
* **Purpose**: LaTeX paper artifacts.
* **Responsibility**: Compiles the MSc thesis / research paper from raw LaTeX text.
* **Inputs**: Matplotlib figures and generated table markdown files.
* **Outputs**: Main compiled PDF file.
* **Dependencies**: `tectonic` or other LaTeX engines.

---

### 18. `scripts/`
* **Purpose**: Operational shell scripts.
* **Responsibility**: One-command drivers for gates (`run_e7.sh`, `run_e9.sh`, `validate_model.sh`).
* **Inputs**: Executable scripts.
* **Outputs**: Processes execution logs and CSV directories.
* **Dependencies**: Bash, standard Unix utils.

---

### 19. `tests/`
* **Purpose**: Unit and regression testing.
* **Responsibility**: Houses unit tests validating the classifier, scheduler, estimator, model, and trust configurations.
* **Inputs**: Test runner commands.
* **Outputs**: Test coverage reports, success/failure statuses.
* **Dependencies**: `pytest`.

---

### 20. `assets/`
* **Purpose**: Visual components.
* **Responsibility**: Holds architectural drawings, diagrams, and project logos.
* **Inputs**: Vector or image files.
* **Outputs**: Rendered website images.
* **Dependencies**: None.

---

## Examples

Below is an illustration of how components import and depend on each other at runtime:

```
  cli/main.py
     │
     ├───► dataplane/proxy.py (runs proxy)
     │        │
     │        ├───► dataplane/classifier.py
     │        └───► dataplane/scheduler.py
     │
     ├───► control/qpc_controller.py (runs QPC)
     │        │
     │        ├───► control/estimator.py
     │        ├───► control/optimizer.py
     │        └───► control/qnetwork_model.py
     │
     └───► lab/server.py (runs React Lab)
```

---

## Notes
> [!IMPORTANT]
> The data plane does not import the control plane. They are strictly decoupled. Telemetry flows asynchronously via HTTP (`GET /control/state`), and configuration adjustments flow via `POST /control/config` as JSON payloads. This architectural boundary makes it easy to replace the control plane or run the proxy standalone.

---

## Related Pages
* [Home](Home.md) — Documentation index.
* [Request Lifecycle](Request-Lifecycle.md) — Tracing request flows through these modules.
* [Developer Guide](Developer-Guide.md) — Coding conventions within each directory.

---

## Navigation Footer
[<- Previous Page: Home](Home.md) | [Home](Home.md) | [Next Page: Installation](Installation.md)
