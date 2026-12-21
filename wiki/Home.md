# MCP-QoS: Adaptive QoS Framework for Multi-Agent MCP Infrastructures

## Introduction
Welcome to the official technical documentation and wiki for **MCP-QoS**, an adaptive Quality of Service (QoS) runtime and capacity-identification framework for Model Context Protocol (MCP) tool serving.

MCP-QoS is designed for multi-agent environments where concurrent autonomous agents share bounded backend resources (such as database connection pools, rate-limited APIs, and filesystems). It acts as a payload-semantic middleware layer, ensuring interactive, latency-critical agent tasks remain responsive even under intense batch or background workloads.

---

## Purpose
In modern agentic systems, AI agents use the Model Context Protocol (MCP) to interact with external tools. When multiple agents (e.g., interactive coding assistants, batch document processors, background crawlers) run concurrently, they drive requests to the same MCP servers and ultimately contend for the same bounded backends. 

This resource contention creates a **latency cliff**:
* **The Knee Phenomenon**: Below a backend's actual capacity threshold, request latency is low and stable. Above it, requests queue *inside* the backend or connection pool where external proxies cannot see or reorder them, causing p99 tail latency to explode.
* **FIFO Limitation**: Naive First-In-First-Out (FIFO) gateways process requests in arrival order, treating human-in-the-loop interactive queries identically to low-priority background scans.

MCP-QoS exists to solve this problem by:
1. **Identifying capacity online**: Finding the throughput "knee" of each backend dynamically via active probing without prior configuration.
2. **Placing enforcement appropriately**: Relocating queueing from the opaque backend to a payload-semantic scheduler at the proxy level.
3. **Prioritizing traffic**: Implementing Weighted Fair Queueing (WFQ) and admission caps based on request tiers.

---

## Explanation

### System Overview
MCP-QoS consists of a payload-semantic proxy (data plane), an optimization and capacity-probing controller (control plane), and a calibrated simulation engine (digital twin). Together, they form a closed-loop feedback system.

```mermaid
graph TD
    subgraph Clients [Agent Tier Clients]
        A1[Interactive Agent]
        A2[Batch Agent]
        A3[Background Agent]
    end

    subgraph DataPlane [MCP-QoS Data Plane]
        GW[MCP-QoS Proxy/Gateway]
        CL[Semantic Classifier]
        SCH[SFQ Scheduler]
        ADM[Admission Control Gate]
        TEL[Telemetry Collector]
    end

    subgraph Servers [MCP Servers]
        S1[PostgreSQL MCP Server]
        S2[Filesystem MCP Server]
        S3[API Gateway Bridge]
    end

    subgraph Backends [Bounded Backends]
        B1[Postgres DB Pool]
        B2[Local Directory]
        B3[External API Stub]
    end

    subgraph ControlPlane [Control Plane]
        EST[Online Estimator]
        MVA[MVA Queueing Model]
        OPT[QPC Optimizer]
        PRB[Capacity Probe]
    end

    %% Client request path
    A1 -- JSON-RPC + X-Agent-Tier --> GW
    A2 -- JSON-RPC + X-Agent-Tier --> GW
    A3 -- JSON-RPC + X-Agent-Tier --> GW

    %% Proxy internal flow
    GW --> CL
    CL --> SCH
    SCH --> ADM
    ADM --> S1 & S2 & S3

    %% Server to backend
    S1 --> B1
    S2 --> B2
    S3 --> B3

    %% Telemetry flow
    TEL -- GET /control/state --> EST
    ADM -. Latency Tracing .-> TEL
    
    %% Controller loop
    EST --> MVA
    MVA --> OPT
    PRB --> OPT
    OPT -- POST /control/config --> GW
```

### Key Components

#### 1. Agent & MCP Client
The end-user application (e.g., Claude Code, Cursor, Claude Desktop, custom scripts) that generates tool execution requests. The client embeds metadata—specifically the priority tier—in its request headers (e.g., `X-Agent-Tier`).

#### 2. Gateway / Proxy
The entry point of the tool execution path. It acts as a reverse proxy speaking the JSON-RPC Model Context Protocol. It intercepts calls to `tools/call`, inspects the payload, schedules them, and proxies them to the underlying target MCP servers.

#### 3. Semantic Classifier
Unlike L4/L7 load balancers, the classifier decodes the JSON-RPC payload of `tools/call`. It maps the target tool (e.g., `db_query` or `file_write`) to its designated **backend**, **cost class** (Small/Medium/Large), and **effect class** (READ/WRITE).

#### 4. Scheduler
A scheduler implementing Start-time Fair Queueing (SFQ) with virtual-time tags. It maintains per-backend queues and schedules requests based on dynamic weights calculated by the control plane, preventing high-volume background tasks from starving latency-critical tiers.

#### 5. Admission Control
An enforcement gate located directly before requests are forwarded to MCP servers. By enforcing backend-specific concurrency caps (`c_b`), it forces queueing to occur in the proxy where the scheduler can reorder requests, rather than in the opaque backend.

#### 6. Backends
The physical or external systems exposing tools. These represent the scarce, bounded resources of the infrastructure:
* **PostgreSQL Database**: Bounded by connection pool constraints.
* **Filesystem**: Bounded by read/write locks and disk IOPS.
* **HTTP API**: Bounded by rate limits and concurrency ceilings.

#### 7. Telemetry & Latency Decomposer
A monitoring engine that records high-resolution timing details (serialize, queue, execution, parsing, and proxy overhead) for every request. Telemetry is aggregated and exposed via a standard `GET /control/state` API.

#### 8. Control Plane (QPC)
The **QoS Placement Controller (QPC)** operates an online feedback loop. It runs at ~1 Hz to analyze telemetry, run change-point estimation, probe backend limits, and recalculate optimization models.

#### 9. Queue Placement Controller (QPC) Probe
A specialized component of the controller that runs an active-probing state machine. It sweeps admission limits downward to locate the throughput knee of undocumented or variable backends without administrator configuration.

#### 10. Runtime
The FastAPI/Uvicorn-based serving daemon (`mcpqos serve`) that orchestrates the proxy, reference servers, estimator, and optimization engines under a unified local execution loop.

---

## Examples

### Intercepting a tool call
To route traffic through the MCP-QoS gateway, clients configure their MCP transport to use the proxy endpoint:

```bash
# Add the MCP-QoS proxy gateway as a remote transport in Claude Code
claude mcp add --transport http guarded http://127.0.0.1:8010/mcp
```

### Request Payload with Tier Metadata
Clients include priority tiers in their HTTP request headers:

```http
POST /mcp HTTP/1.1
Host: 127.0.0.1:8010
X-Agent-Tier: interactive
Content-Type: application/json

{
  "jsonrpc": "2.0",
  "method": "tools/call",
  "params": {
    "name": "db_query_simple",
    "arguments": {
      "sql": "SELECT name FROM users WHERE id = 42;"
    }
  },
  "id": 1
}
```

---

## Notes
> [!NOTE]
> **Scope of Artifact**: MCP-QoS is a systems research framework built to study adaptive QoS scheduling and capacity identification. While fully operational, it is scoped as a research prototype rather than a production-hardened cloud gateway.

---

## Related Pages
* [Architecture](Architecture.md) — Detailed layout of the codebase modules.
* [Installation](Installation.md) — Getting the framework set up on your machine.
* [Quick Start](Quick-Start.md) — Running your first workload and viewing telemetry.
* [CLI Reference](CLI-Reference.md) — Command-line syntax and option tables.
* [Configuration](Configuration.md) — Details on environment variables and policies.
* [Request Lifecycle](Request-Lifecycle.md) — Visual trace of an incoming request.
* [Data Plane](Data-Plane.md) — The proxy, classifier, scheduler, and gate.
* [Control Plane](Control-Plane.md) — Telemetry, optimization, and closed-loop feedback.
* [Queue Placement Controller](Queue-Placement-Controller.md) — Active probing and capacity discovery.
* [Theory](Theory.md) — Closed queueing networks, MVA models, and mathematical formulation.
* [Experiments](Experiments.md) — Harness details and validation logs for E1–E15.
* [Figures](Figures.md) — Plot descriptions and interpretations.
* [Research Paper](Research-Paper.md) — Thesis framing, research questions, and contributions.
* [Research Handbook](Research-Handbook.md) — Reviewing the 4-volume design manual.
* [Dashboard](Dashboard.md) — The Research Lab web UI.
* [Deployment](Deployment.md) — Local, Docker, and multi-backend scenarios.
* [Backends](Backends.md) — Integrations with Postgres, APIs, and file structures.
* [Simulation](Simulation.md) — Calibrating and running the SimPy digital twin.
* [Performance](Performance.md) — Overhead and efficiency metrics.
* [Troubleshooting](Troubleshooting.md) — Handling common errors and exceptions.
* [Developer Guide](Developer-Guide.md) — Guide to adding backends or experiments.
* [Contributing](Contributing.md) — Pull request guidelines and code style rules.
* [Roadmap](Roadmap.md) — Release notes and future milestones.
* [FAQ](FAQ.md) — Comprehensive technical questions.
* [Glossary](Glossary.md) — Term definitions.
* [API Reference](API-Reference.md) — Web controllers and telemetry schema.
* [License](License.md) — Citation info and copyright notices.

---

## Navigation Footer
Home | [Next Page: Architecture](Architecture.md)
