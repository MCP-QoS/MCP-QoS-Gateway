# MCP-QoS: Quick Start

## Introduction
This Quick Start guide gets a minimal instance of the MCP-QoS gateway running, sets up a real resource backend, runs a concurrent agent workload, and displays real-time telemetry on the dashboard.

---

## Purpose
A quick start flow allows developers and operators to verify the end-to-end functionality of the data plane, control plane, and telemetry loops. Running these steps locally verifies that the scheduler correctly intercepts calls, routes them to backend resources, and feeds timing state to the Research Lab UI.

---

## Explanation

Follow these steps to run a local MCP-QoS instance:

### Step 1: Start the Backend
MCP-QoS can run in front of a real Postgres database pool. To launch a throwaway, Docker-free local PostgreSQL cluster on port `5433` and populate it with seed tables, run:
```bash
make pg-local
```
*(Alternatively, if you prefer Docker, you can run `make pg` to start PostgreSQL in a container.)*

To run experiments that hit rate-limited HTTP APIs, also start the API stub server in another terminal window:
```bash
make api
```
*(Starts a simulated backend on port `8002`.)*

### Step 2: Start the Gateway & Server
To bring up the MCP-QoS gateway, the reference MCP server, and the QPC controller together using the CLI, run:
```bash
mcpqos serve --api-stub
```
This single command spins up:
1. The **API Stub** on port `8002`
2. The **Reference MCP Server** on port `8001`
3. The **MCP-QoS Proxy/Gateway** on port `8010` (with QoS enabled)
4. The **QPC Controller** loop (observing proxy telemetry and updating weights and caps)

### Step 3: Start the Dashboard (Research Lab)
To build and launch the React-based Research Lab interface, open a new terminal window and run:
```bash
# Build the React web frontend (compiles to dist/)
make lab-build

# Serve the Lab web dashboard
make lab
```
Now, open your browser and navigate to **`http://127.0.0.1:8100`**. You will see the Workflow Studio, the Live Telemetry HUD, and the Digital Twin topology node graphs.

### Step 4: Run a Workload
To drive concurrent traffic through the proxy and simulate agent behavior, use the multi-process load generator. 

In a new terminal window, execute:
```bash
# Start 20 concurrent interactive agents executing simple reads/writes
make load N=20 TIER=interactive CALLS=15
```
Or run a mixed-tier workload using the python runner:
```bash
# Drive a multi-process load of 8 interactive, 28 batch, and 28 background agents
python -m experiments.e4_qos_compare --interactive 8 --batch 28 --background 28 --calls 12 --multiprocess --label test_run
```

### Step 5: Observe Telemetry
While the load generator is running, you can watch the system adapt:
* **In the terminal**: The `load` command will output p50, p95, and p99 latency stats.
* **On the Web Dashboard (`http://127.0.0.1:8100`)**: The nodes in the Workflow Studio will pulse, and graphs will display active queues, queue sizes, and controller-assigned weights/caps updating live.
* **Raw JSON API**: Query the active state endpoint:
  ```bash
  curl http://127.0.0.1:8010/control/state
  ```

### Step 6: Stop Everything
To stop the workloads and servers:
1. Press `Ctrl+C` in the `mcpqos serve` terminal to terminate the proxy, reference server, and controller.
2. Press `Ctrl+C` in the `make lab` terminal to stop the web UI.
3. Tear down the throwaway Postgres cluster:
   ```bash
   make pg-local-down
   ```

---

## Examples

### Running on custom ports
If the default ports are occupied, you can override them on startup:
```bash
# Start the runtime with custom proxy port 8090 and server port 8091
MCPQOS_PROXY_PORT=8090 MCPQOS_SERVER_PORT=8091 mcpqos serve --no-controller
```

---

## Notes
> [!WARNING]
> Ensure that you run `make pg-local-down` after you are finished. The local PostgreSQL cluster writes data directly under a temporary directory `.localpg/` in the workspace root, which will be cleaned up by this command.

---

## Related Pages
* [Installation](Installation.md) — Getting dependencies set up.
* [CLI Reference](CLI-Reference.md) — Commands and flags.
* [Dashboard](Dashboard.md) — How to navigate the Research Lab.

---

## Navigation Footer
[<- Previous Page: Installation](Installation.md) | [Home](Home.md) | [Next Page: CLI Reference](CLI-Reference.md)
