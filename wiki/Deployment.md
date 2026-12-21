# MCP-QoS: Deployment Guide

## Introduction
MCP-QoS can be deployed in environments ranging from a single developer machine to multi-container Docker topologies, and ultimately multi-node Kubernetes clusters fronting production backends. This guide explains how to package, deploy, and scale the proxy gateway, control plane, and observability components.

---

## Purpose
Deploying low-latency traffic controllers requires strict management of network ports, process boundaries, database connections, and container states. Standardizing deployment configurations across development, staging, and production environments minimizes latency overhead, prevents port conflicts, and ensures telemetry scrapes remain consistent.

---

## Explanation

### 1. Single-Machine Deployment (Development)
The primary loop for local development and testing runs directly on the host OS:
1. **Virtual Environment**: Set up using python-venv:
   ```bash
   make venv
   ```
2. **Local PostgreSQL**: Spin up a Docker-free throwaway PostgreSQL cluster listening on port `5433`:
   ```bash
   make pg-local
   ```
3. **Serving Stack**: Bring up the proxy, reference server, and QPC loop:
   ```bash
   mcpqos serve --api-stub
   ```

---

### 2. Docker Deployment
For containerized local testing, the project provides a Dockerfile at the repository root and a Docker Compose configuration.

#### Building the Runtime Image
The runtime image installs the `mcpqos` CLI on top of a `python:3.11-slim` image:
```bash
docker build -t mcp-qos .
```
You can execute subcommands directly within the container:
```bash
# Run environment check inside the container
docker run --rm mcp-qos mcpqos doctor
```

#### Multi-Container Setup (Docker Compose)
To run the proxy gateway in front of a containerized PostgreSQL instance, use the provided `docker-compose.yml`:
```bash
docker compose up
```
This deploys:
* `postgres`: alpine PostgreSQL database on port `5433`
* `mcpqos`: The gateway container running `mcpqos serve` on port `8010`, connected via internal networking.

---

### 3. Production Deployment Architecture
In production, MCP-QoS runs as a gateway layer between agent frameworks (e.g. Claude Code, Cursor) and core enterprise resources:

```
                  ┌──────────────────────────────────────────────┐
                  │                 CLIENT LAYER                 │
                  │   Claude Code / Cursor / Claude Desktop      │
                  └──────────────────────┬───────────────────────┘
                                         │ JSON-RPC (HTTP)
                                         ▼
                  ┌──────────────────────────────────────────────┐
                  │               LOAD BALANCER                  │
                  └──────────────────────┬───────────────────────┘
                                         │ Port 8010
                                         ▼
                  ┌──────────────────────────────────────────────┐
                  │             MCP-QoS PROXY FLEET              │
                  │   (FastAPI/Uvicorn, token-bucket, WFQ)       │
                  └──────┬──────────────────────┬─────────┬──────┘
                         │                      │         │
       Telemetry (2 Hz)  │                      │         │
                         ▼                      │         │
  ┌──────────────────────────────┐              │         │
  │     QPC CONTROLLER DAEMON    │              │         │
  │  (Online MVA + Capacity ID)  │              │         │
  └──────────────┬───────────────┘              │         │
                 │ POST /control/config         │         │
                 ▼                              ▼         ▼
  ┌──────────────────────────────┐        ┌──────────┐┌──────────┐
  │     OBSERVABILITY STACK      │        │postgres  ││ api      │
  │  (Prometheus, Redis, Grafana)│        │MCP Server││MCP Server│
  └──────────────────────────────┘        └────┬─────┘└────┬─────┘
                                               │           │
                                               ▼           ▼
                                          [Postgres DB] [Web API]
```

#### Production Checklist:
1. **Heterogeneous Backends**: Front all target MCP servers with a single gateway proxy. Point agent clients at the proxy endpoint (`http://<gateway>:8010/mcp`).
2. **Kubernetes Multi-Replica Scaling**:
   * Deploy the proxy fleet as a Kubernetes Deployment.
   * **Important**: Turn off Kubernetes Horizontal Pod Autoscaler (HPA) for target MCP servers. Instead, let the QPC controller scale MCP replicas ($K$) up or down based on MVA bottleneck predictions via Kubernetes API endpoints.
3. **State Persistence**: Ensure the QPC container has write access to the state directory (default: `~/.mcpqos`) to persist its capacity-probing history (`probe_state.json`) across redeployments.

---

### 4. Observability Stack
For production traffic tracking, deploy the observability services using the Docker Compose profile:
```bash
docker compose --profile observability up
```
This launches:
* **Redis (`6379`)**: Used as the shared state store when token-bucket rate limits are enabled across multiple proxy instances.
* **Prometheus (`9090`)**: Scrapes `/metrics` endpoints from the gateway proxies.
* **Grafana (`3000`)**: Visualizes real-time scheduling delay and SLO compliance percentages.

---

## Examples

### Docker Run CLI Example
To run the proxy container standalone on port `8090` without database connections:
```bash
docker run --rm -p 8090:8010 --name mcp_gateway mcp-qos
```

### Docker Compose Service Override
To override default environment variables, provide them in your docker command:
```yaml
services:
  mcpqos:
    build: .
    environment:
      - DATABASE_URL=postgresql://user:pass@host:5432/db
      - PG_POOL_MAX=16
      - QOS_ENABLED=1
```

---

## Notes
> [!CAUTION]
> The default password `mcpqos` specified in `docker-compose.yml` is meant for local evaluation only. Always override `POSTGRES_PASSWORD` and `DATABASE_URL` using environment variables or secret managers before deploying to production.

---

## Related Pages
* [Installation](Installation.md) — Prerequisites to build images.
* [Configuration](Configuration.md) — List of environment tunables.
* [Backends](Backends.md) — Configuring connections to target stores.

---

## Navigation Footer
[<- Previous Page: Dashboard](Dashboard.md) | [Home](Home.md) | [Next Page: Backends](Backends.md)
