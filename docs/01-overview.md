# 01 — Overview

## What this is

MCP-QoS is a testbed and control system for **Quality of Service on the Model Context
Protocol (MCP) tool-serving layer**. When many AI agents call tools through MCP servers
that share a bounded backend (a database connection pool, a rate-limited API), the backend
becomes the bottleneck and latency collapses under load. MCP-QoS asks — and answers with a
running system — *where* in the stack QoS should be enforced to protect the requests that
matter, and builds a controller that makes that placement decision automatically.

## The problem

MCP is stateless request/response: an agent sends a JSON-RPC `tools/call`, the server runs
the tool, and returns a result. That is simple until:

1. **Many agents run at once.** Interactive coding assistants, batch pipelines, and
   background crawlers all hit the same MCP servers.
2. **The servers share a bounded backend.** Three MCP server replicas in front of one
   Postgres with a pool of 8 connections do not give you 3× the database — they give you
   one pool of 8, contended.
3. **The backend has a knee.** Below the pool size, latency is flat. Above it, requests
   queue for a connection and the p99 latency cliff appears — we measured p99 climb from
   **12 ms (1 agent) to 1451 ms (64 agents)** on a pool of 8.

Once the backend saturates, a naive FIFO proxy treats a latency-critical interactive call
identically to a background crawl. The interactive agent's SLO is destroyed by traffic that
did not need to be fast. Standard API gateways cannot fix this well because they are
**opaque** — they see HTTP, not the typed tool call, so they cannot tell which shared
backend a request will hit or how expensive it will be.

## The idea

Put a **payload-semantic proxy** in front of the (unmodified, stateless) MCP servers. It
reads the typed JSON-RPC call and derives, per request:

- the **tier** (interactive / batch / background) from a header + call-rate fallback,
- the **effect class** (READ / WRITE / EXTERNAL),
- the **cost class** (S / M / L),
- the **backend** the call will hit (which Postgres, which API).

With that, the proxy can do what an opaque gateway cannot: **weighted fair queuing** by
tier and **per-backend admission control** that keeps each shared backend below its knee —
throttling only the class hitting the hot backend, so an interactive call jumps ahead of a
batch call *and* is not stuck behind an over-admitted backend queue.

Then a **control plane** decides the enforcement configuration online. The **QoS Placement
Controller (QPC)** watches live telemetry, estimates backend capacity, and every control
interval chooses *whether* to enforce, *what weights* to use, and *what admission caps* to
set — adapting to the regime instead of relying on a hand-tuned static config.

## Research questions

| RQ | Question |
|---|---|
| RQ1 | How does MCP tool-serving latency degrade under multi-agent concurrency over a shared backend? |
| RQ2 | Can a queueing-network model predict that degradation and locate the bottleneck? |
| RQ3 | **Where should QoS be enforced** (MCP layer / API layer / scale-out) and can a controller place it better than any static choice? |
| RQ4 | Does payload-semantic scheduling beat opaque (HTTP-only) scheduling on session-SLO? |
| RQ5 | How does the bottleneck *migrate* as you scale MCP replicas over a fixed backend? |
| RQ6 | Can the controller hold SLO under workload/distribution shift? |
| RQ7 | Do the testbed findings extrapolate (via a calibrated simulator) to thousands of agents and multiple backends? |

## Contributions

The thesis is organized around five contributions. Each maps to code in this repo.

| ID | Contribution | Where it lives |
|---|---|---|
| **C-A** | **QoS Placement Controller** — a receding-horizon placement controller that chooses cross-layer QoS placement online (the headline). | [`control/qpc_controller.py`](../control/qpc_controller.py), [`control/optimizer.py`](../control/optimizer.py) |
| **C-B** | **Queueing-network model** of the agent tool-serving stack that predicts the cliff and the contention-migration knee. | [`control/qnetwork_model.py`](../control/qnetwork_model.py) |
| **C-C** | **Payload-semantic classification & scheduling** — tier/cost/effect/backend from the typed call, driving WFQ + backend admission. | [`dataplane/classifier.py`](../dataplane/classifier.py), [`dataplane/scheduler.py`](../dataplane/scheduler.py) |
| **C-D** | **Online estimation & adaptation** — live capacity/arrival/service estimates + change-point detection feeding the controller. | [`control/estimator.py`](../control/estimator.py) |
| **C-E** | **Calibrated simulator** — a discrete-event twin, validated to the rig (Gate G5), for regimes the physical rig can't reach. | [`simulator/`](../simulator/) |

Two cross-cutting narrower claims recur in the code as `CN2` (payload-semantic vs opaque),
`CN3` (contention migration / the knee), `CN4` (dynamic tiering fallback), and `CN5`
(latency decomposition).

## Honest novelty position

The agent-serving / agent-QoS space filled up fast in 2025–2026, so the novelty is a
**precise delta**, not the broad topic. A scoop-check (see [14 — Related Work](14-related-work.md))
found close neighbours — **HiveMind** (arXiv:2604.17111), AgentRM, CONCUR (transparent proxies
that *reactively* admit/backpressure concurrent agents on a shared API), **SLOs-Serve** /
HexAGenT / FairBatching (SLO-aware serving at the LLM/GPU layer), and **Aequitas** (SIGCOMM'22,
WFQ+admission for RPC SLOs). What is therefore **not** claimed novel:

- **WFQ / SFQ** virtual-time fair queuing (Parekh–Gallager; Aequitas) — building block.
- **Token bucket** rate policing — classic.
- **Load-dependent MVA** for closed networks (Reiser–Lavenberg) — textbook; its value here is
  predicting *this* system's cliff within a bounded error, fast enough to call in the loop.
- **Admission / priority scheduling for agent contention** — HiveMind/AgentRM/CONCUR do this.
- **"First QoS for MCP"** — the space is active; do not claim it.

The **defensible novelty** is the specific *combination*, unclaimed at the MCP tool layer:
cross-layer QoS **placement** (C-A) + **online backend-capacity identification by active
probing** (C-A′/C-D, the strongest differentiator — neighbours are reactive, not identifying) +
the calibrated **model/twin** (C-B/C-E) + **runtime adaptation under capacity shift**, with the
payload-semantic data plane (C-C) as the enabler. The one-sentence claim, plus per-paper deltas
and the required HiveMind head-to-head, live in [14 — Related Work](14-related-work.md).
Semantic *elision* (a third lever using MCP effect semantics) is deferred there as future work
(Paper 2), not this paper's headline.

## Where to go next

- Want the shape of the system? → [02 — Architecture](02-architecture.md)
- Want to run it? → [03 — Getting Started](03-getting-started.md)
- Want the controller internals? → [05 — Control Plane](05-control-plane.md)
- Want the numbers and gates? → [07 — Experiments & Gates](07-experiments-and-gates.md)
