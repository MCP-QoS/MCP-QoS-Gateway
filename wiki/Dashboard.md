# MCP-QoS: Dashboard & Research Lab

## Introduction
The **MCP-QoS Research Lab** is the interactive control center of the project. It consists of a FastAPI backend orchestrator and a React 18 frontend dashboard that visualizes request pathways, tracks live metrics, launches benchmark experiments, displays compiled paper figures, and offers a pipeline editor for QoS design.

---

## Purpose
Evaluating and debugging multi-process feedback systems is difficult when operators are forced to monitor raw terminal logs, tail JSONL trace outputs, and manually edit YAML configurations across multiple shells. The Research Lab exists to consolidate these operations into a unified browser interface. By visualizing the data plane's queues and the controller's capacity probes in real-time, the Lab makes system behavior inspectable.

---

## Explanation

### 1. Research Lab Architecture
The Research Lab operates as a decoupled overlay on top of the gateway runtime:
* **Frontend (`lab/web`)**: A single-page application built on React 18, TypeScript, Tailwind CSS, zustand (state management), ECharts, and React Flow (graph visualization). It features a true-black monochrome theme with a separate color palette for charts to ensure legibility.
* **Backend (`lab/server.py`)**: A FastAPI web server that acts as a process orchestrator. It spawns the proxy, the reference MCP server, the QPC controller, and the load generator as child processes. It queries the proxy's `/control/state` endpoint at 2 Hz and broadcasts consolidated telemetry frames to all connected browsers over WebSockets.

---

### 2. Dashboard KPIs & Controls
The main **Dashboard** view provides status monitoring and manual controls:
* **Live KPIs**: Displays critical metrics, including the interactive tier's $p99$ latency compared to the $150\text{ ms}$ SLO target, total throughput (RPS), and active backend utilization.
* **Harness Actuations**: Start, pause, or stop individual components of the stack (proxy, server, API stub, controller, and load generator) directly from the UI.
* **Event Feed**: A real-time timeline logging controller updates, capacity adjustments, and workload change-point triggers.

---

### 3. Digital Twin Visualization (React Flow)
The **Digital Twin** view displays the system's operational topology as an interactive node graph:
* **Graph Structure**: Displays the request flow from Tiers $\to$ Proxy $\to$ Scheduler (WFQ) $\to$ Admission Gates $\to$ MCP Servers $\to$ Bounded Backends.
* **Dynamic Packets**: Visualizes requests as animated colored dots flowing along edges, with speeds proportional to execution latencies.
* **Telemetry HUD**: A floating overlay displaying current scheduler queue sizes, active connection slot counts, and the controller's probe phase (`idle`, `down`, or `settled`).
* **Node Inspector**: Clicking on any node (e.g. the PostgreSQL gate or the WFQ scheduler) opens an inspector panel showing raw parameters, queue sizes, and EWMA estimator variables.

---

### 4. Workflow Studio (n8n-style Editor)
The **Workflow Studio** offers an interactive editor for designing QoS structures:
* **Drag-and-Connect**: Users can wire up customized routing paths from agent clients to backends.
* **Compile & Deploy**: Compiles the editor's visual graph into a JSON payload and deploys it live to the proxy gateway via `POST /control/config`.
* **Experiment Runner**: Configures per-tier agent counts, load profiles (steady, ramp, or burst), durations, and seeds to execute reproducible experiment records.
* **Controller Inspector**: Evaluates the QPC's mathematical decisions, showing the sigmoid objective $J$, predicted-vs-observed latencies, and applied weight/cap increments.

---

### 5. Results Page & Paper Artifacts
The **Results** page (`/figures`) provides a portal for reviewing compiled data:
* **Saved Runs Table**: Lists historical experiment metadata files (`results/*.meta.json`) showing dates, policies, and attained objectives.
* **Figures Portal**: Renders Matplotlib plots (`f1_degradation.png`, `f6_qpc_vs_static.png`, etc.) directly from the `results/figures/` directory.
* **Statistics Table**: Displays the compiled LaTeX statistics table (`results/tables/evaluation.md`) with bootstrap confidence intervals and Mann–Whitney U significance counts.

---

## Examples

### Building and Serving the Lab
To compile the React frontend and serve the dashboard locally:
```bash
# Build Vite/TypeScript bundle
make lab-build

# Launch FastAPI orchestrator on port 8100
make lab
```

### Hot-Reload Development (Vite Dev Server)
To run a frontend development server on port `5175` with hot module replacement (HMR), proxying API and WebSocket traffic to the FastAPI backend:
```bash
make lab-web
```

---

## Notes
> [!WARNING]
> The Research Lab's workload runner (`lab/loadgen.py`) executes client agents within a single Python event loop. This is suitable for visual dashboard telemetry, but can bottle-neck the client process at high concurrencies. **Headless validations and paper figures must be generated using the multi-process load generator (`load_generator/mp_runner.py` / `make e7/e9`)**.

---

## Related Pages
* [CLI Reference](CLI-Reference.md) — Running the `mcpqos lab` command.
* [Experiments](Experiments.md) — Workloads visualizable on the dashboard.
* [Theory](Theory.md) — Analytical foundations of the Digital Twin.

---

## Navigation Footer
[<- Previous Page: Research Handbook](Research-Handbook.md) | [Home](Home.md) | [Next Page: Deployment](Deployment.md)
