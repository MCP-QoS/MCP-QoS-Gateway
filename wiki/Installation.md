# MCP-QoS: Installation

## Introduction
Setting up MCP-QoS requires configuring a Python 3.11+ virtual environment, and optionally preparing a local PostgreSQL database or Docker to support measured contention experiments. This page provides a comprehensive walkthrough for installing the core packages, executing editable developer configurations, and verifying the health of the environment using the diagnostic commands.

---

## Purpose
A properly configured environment is essential to ensure that experimental measurements (e.g., latency cliffs, capacity identification, scheduler weights) are accurate and reproducible. Because the proxy performs nanosecond-level latency decomposition and the controller coordinates multi-process load generators, this guide ensures all system dependencies, network ports, and runtime tools are verified before launching workloads.

---

## Explanation

### 1. Requirements

#### Python 3.11+
MCP-QoS is built using modern Python constructs, including `from __future__ import annotations` and PEP 604 union types. Ensure your local Python version is at least 3.11:
```bash
python3 --version
```

#### Bounded Backends (Optional but Recommended)
While the reference server can fall back to simulated delays, reproducing real latency cliffs requires a physical backend:
* **PostgreSQL (v14+)**: Used as the database backend. You can run Postgres via Docker or compile/run it locally.
* **Node.js (v18+) & npx**: Required to build the React Research Lab frontend and run the real-MCP-server bridge (`make e11` / `make e12`).

---

### 2. Getting the Code
Clone the repository to your local workspace:
```bash
git clone https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git
cd MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures
```

---

### 3. Core Installation

#### standard virtualenv installation
To install all runtime dependencies and create a dedicated `.venv` virtual environment, use the provided `Makefile`:
```bash
make venv
```
This target executes:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
This installs the core dependencies:
* `fastapi` and `uvicorn` (proxy, reference server, and lab backend)
* `httpx` (asynchronous HTTP communications)
* `numpy`, `scipy`, and `matplotlib` (estimator models, optimizer calculations, and plotting)
* `simpy` (digital twin simulator)

---

### 4. Development Install (Editable)
To install the `mcpqos` executable CLI in editable mode so that changes to the source files are immediately reflected in the command shell, run:
```bash
pip install -e .
```
This maps the project package to your path and registers the `mcpqos` binary entry point.

---

### 5. Verification

#### The Doctor Command
MCP-QoS ships with a diagnostics command to verify dependencies, check Python versions, check if required network ports are free, and locate optional tools on the `PATH`. Run it using:
```bash
mcpqos doctor
```
An example of successful output:
```
MCP-QoS 1.0.0 — environment check

  ✓ Python 3.11.5 (need ≥ 3.11)
  ✓ import fastapi
  ✓ import uvicorn
  ✓ import httpx
  ✓ import numpy
  ✓ import scipy
  ✓ import matplotlib
  ✓ import simpy
  ✓ port 8010 free (proxy)
  ✓ port 8001 free (reference server)
  ✓ port 8002 free (api stub)
  ✓ psql on PATH  (optional: measured PostgreSQL experiments)
  ✓ npx on PATH  (optional: real MCP-server experiments)
  ✓ node on PATH  (optional: Research Lab UI)

Ready. Try:  mcpqos serve   or   mcpqos benchmark smoke
```

#### Run the G0 Smoke Test
Verify that the data plane, latency decomposer, and reference servers are working together by running the Gate G0 smoke test:
```bash
make smoke
```
Or run the Python script directly:
```bash
.venv/bin/python scripts/smoke_test.py
```
If the round-trip succeeds and a trace log row is written to the results directory, you will see:
```
GATE G0 PASSED
```

---

## Examples

### Overriding Python Paths
If your default `python3` points to an older version, or you have multiple installations, specify the correct interpreter to create the venv:
```bash
# Example forcing Python 3.12
make venv PYTHON=python3.12
```

### Checking for Port Conflict
If `mcpqos doctor` indicates that a port is not free, you can identify what process is holding it:
```bash
# Check what is listening on the default proxy port 8010
lsof -i :8010
```

---

## Notes
> [!IMPORTANT]
> If another application is listening on port `8000` (a common default port for local development servers), the smoke tests or proxy startup might communicate with the wrong backend. The MCP-QoS gateway has been configured to bind to port **`8010`** by default for experimental safety.

---

## Related Pages
* [Architecture](Architecture.md) — Explaining modules and directory layouts.
* [Quick Start](Quick-Start.md) — Commands to run workload tests.
* [CLI Reference](CLI-Reference.md) — Syntax of all command-line operations.

---

## Navigation Footer
[<- Previous Page: Architecture](Architecture.md) | [Home](Home.md) | [Next Page: Quick Start](Quick-Start.md)
