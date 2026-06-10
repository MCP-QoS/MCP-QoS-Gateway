# MCP-QoS: A Service-Level Objective Framework for Model Context Protocol Tool Providers

**Status:** Actively open research field — zero academic competition as of June 2026  
**Target Venue:** ICPE 2027 (primary) · Middleware 2027 (secondary)  
**Team:** Inferia Engineering  
**Timeline:** 7 months to submission-ready paper  

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Novelty Claims](#2-novelty-claims)
3. [Background — What MCP Is](#3-background--what-mcp-is)
4. [The Core Problem](#4-the-core-problem)
5. [The Three-Tier Agent Model](#5-the-three-tier-agent-model)
6. [The Research Gap](#6-the-research-gap)
7. [Three-Part Research Contribution](#7-three-part-research-contribution)
8. [Formal SLO Model](#8-formal-slo-model)
9. [System Architecture](#9-system-architecture)
10. [Component Deep-Dives](#10-component-deep-dives)
11. [Implementation Plan](#11-implementation-plan)
12. [Experimental Methodology](#12-experimental-methodology)
13. [Paper Structure](#13-paper-structure)
14. [Scheduling Mechanisms Comparison](#14-scheduling-mechanisms-comparison)
15. [Transport Protocol Comparison](#15-transport-protocol-comparison)
16. [Related Work and Differentiation](#16-related-work-and-differentiation)
17. [Reviewer Objections and Answers](#17-reviewer-objections-and-answers)
18. [Month-by-Month Timeline](#18-month-by-month-timeline)
19. [Resource Requirements](#19-resource-requirements)
20. [Open Problems and Future Work](#20-open-problems-and-future-work)
21. [Prioritized Reading List](#21-prioritized-reading-list)
22. [Risk Mitigation](#22-risk-mitigation)

---

## 1. Executive Summary

MCP (Model Context Protocol) is the dominant standard connecting LLM agents to external tools, with 97 million monthly SDK downloads and 13,000+ production servers as of 2026. Despite this scale, **no academic work has characterized MCP server performance under multi-agent concurrent load, defined formal SLOs for tool providers, or built a QoS enforcement layer for MCP**.

MCP-QoS fills this gap with three contributions:

1. **Characterization study** — first published degradation curves for MCP under concurrent agent load, with per-component latency decomposition (serialization / transport / tool execution / parsing)
2. **Formal SLO model** — per-tier latency contracts for interactive, batch, and background agents, grounded in Parekh-Gallager queuing delay bounds
3. **Transparent QoS proxy** — token bucket + WFQ + adaptive throttle enforcing SLOs with no MCP server modification required

Expected main result: **99%+ SLO compliance for interactive agents under 50-agent mixed load**, versus ~62% baseline FIFO compliance. Proxy overhead: **under 3ms P99**.

---

## 2. Novelty Claims

### What is genuinely novel

| Claim | Why novel |
|---|---|
| MCP degradation curves under multi-agent load | Data does not exist anywhere. First measurement study. |
| Session-context-aware tier classification | Priority is a property of the agent session, not the request type. No existing QoS framework models this. The same agent is interactive at 9am, background at 3am. |
| Formal SLO model for tool providers | No paper has defined what "P99 SLO" means for an MCP tool provider, including session-level composition across sequential calls. |
| Parekh-Gallager bounds applied to agent tool scheduling | Classic networking theorem, never applied at the LLM agent tool protocol layer. |
| Per-component latency decomposition of MCP calls | No published breakdown of serialization / queue / execution / parsing for MCP. |

### What is not novel (do not claim)

The individual mechanisms — token buckets, weighted fair queuing, sliding window P99 tracking, adaptive throttling — are 20–30 year old networking and systems concepts. The novelty is in the **domain application, the formal model, and the first empirical data**, not in inventing new algorithms.

### The honest competitive window

Zero academic competition confirmed as of June 2026. However, the MCP ecosystem is moving fast. If a well-resourced lab (MIT, CMU, ETH Zurich) targets this, they could publish first within 6 months. **The characterization study alone is the most defensible contribution** — even if someone publishes a QoS proxy first, rigorous measurement studies are independently publishable and hard to scoop because they require actually building and running the testbed.

---

## 3. Background — What MCP Is

### The standardization problem MCP solves

Before MCP: 10 agents × 20 tools = 200 custom integrations. MCP turns this into a standard protocol — an agent speaks MCP, a tool speaks MCP, they connect automatically. It is to AI agents what HTTP is to web browsers.

### Technical foundation

MCP is built on **JSON-RPC 2.0**. A tool call looks like:

```json
{
  "jsonrpc": "2.0",
  "id": "call-001",
  "method": "tools/call",
  "params": {
    "name": "search_web",
    "arguments": { "query": "RWTH Aachen research groups" }
  }
}
```

### The three parties

- **MCP Client (agent)** — the AI application that wants to use tools (LangGraph, AutoGen, Claude Code, any agent framework). Initiates all requests.
- **MCP Server (tool host)** — exposes one or more tools over the protocol. Each tool has a name, description, and JSON schema for its arguments.
- **Transport layer** — primarily **Streamable HTTP** as of the June 2025 spec revision (deprecated SSE). This is the production deployment model MCP-QoS targets.

### The full call lifecycle

```
Agent
  → serialize JSON-RPC request
  → HTTP POST to MCP server
  → MCP server: receive, validate, dispatch
  → tool executes (DB query / API call / file read)
  → MCP server: serialize JSON-RPC response
  → HTTP response back to agent
  → agent: deserialize, use result
```

Every step takes time. Total end-to-end latency is the sum of all steps. MCP-QoS is the first work to measure each step separately.

### Scale context

- 97 million monthly SDK downloads (early 2026)
- 13,000+ public MCP servers
- Adopted by OpenAI, Google, Microsoft, Anthropic
- Donated to Linux Foundation's Agentic AI Foundation (December 2025) — vendor-neutral open standard

---

## 4. The Core Problem

### The single-agent assumption

MCP was designed and documented assuming one agent talks to one server at a time. All protocol specs, example servers, and tutorials show single-client → single-server. This breaks in production.

### What production actually looks like

**Scenario A — Enterprise assistant platform**  
500 employees with an internal AI assistant. At 9am Monday, 200 agents start simultaneously. Each makes 5–20 tool calls per session. That is up to 4,000 tool calls in a short burst, all hitting the same MCP servers.

**Scenario B — Automated pipeline**  
50 background agents process customer records nightly, each calling a database MCP server hundreds of times. These are low-urgency tasks that should not interfere with next-day interactive agents.

**Scenario C — Mixed workload**  
100 interactive coding agents (latency-sensitive) + 30 background CI/CD agents (latency-tolerant) sharing the same `read_file`, `run_tests`, `search_docs` MCP servers.

### Three failure modes without QoS

**Head-of-line blocking**  
A slow background agent's database query occupies the MCP server while an interactive user waits for a simple file read. The user experiences 2-second latency for a 50ms operation because a background job is ahead in the queue.

**SLO collapse under load**  
At 10 concurrent agents, P99 might be 200ms. At 50 concurrent agents, P99 might be 3 seconds — a 15× degradation that no one measured or predicted. One known production incident: 20 out of 22 requests failed with just 20 simultaneous connections.

**No tenant isolation**  
A runaway agent (infinite tool-call loop bug) can saturate the MCP server and deny service to all other agents. No rate limiting, no circuit breaking, no fairness guarantee.

---

## 5. The Three-Tier Agent Model

This is the conceptual foundation of MCP-QoS. Every agent session is classified into one of three tiers.

### Tier 1: Interactive Agents

**Definition:** An agent session where a human user is actively waiting for a response.

**Examples:**
- Developer using AI coding assistant in Cursor/VS Code
- Employee asking enterprise chatbot a question in real-time
- Customer interacting with an AI support agent
- Data analyst asking a Claude-powered BI tool to query a database

**Latency requirement:** Users notice latency above 200–300ms. Anything above 1 second feels broken.
- SLO target: **P99 < 150ms** per tool call
- SLO compliance target: **99%**

**Characteristics:**
- Relatively few concurrent sessions (bounded by active human users)
- Each session: 3–15 sequential tool calls
- Irregular, bursty arrival pattern (spikes at business hours)
- Zero tolerance for head-of-line blocking

**QoS parameters:**
- Token bucket: capacity=20, refill=10/sec
- WFQ weight: 8 (out of 14 total)
- Share of capacity: ~57%

---

### Tier 2: Batch Agents

**Definition:** An agent processing a defined workload in the background, not tied to a waiting human, but required to finish within a time window (minutes to hours).

**Examples:**
- Agent processing 500 customer support tickets per hour
- Agent ingesting and indexing new company documents daily
- Automated code review agent running on every pull request (developer submitted and moved on)
- Agent generating weekly business reports from databases

**Latency requirement:** Individual calls do not need to be fast, but the total batch must finish within a time window. At 500 tickets × 3 tool calls × P99=500ms = 12.5 minutes. Acceptable. At P99=5s = 2+ hours. Misses the hourly SLO.

**Important distinction from Background:** Batch agents have real deadlines. A ticket routing batch that takes 4 hours instead of 1 hour has a business impact. Background agents have no deadline at all.
- SLO target: **P99 < 500ms** per tool call
- SLO compliance target: **95%**

**Characteristics:**
- Moderate concurrency (10–50 agents)
- High call volume per agent (hundreds of tool calls)
- Predictable, scheduled arrival pattern
- Tolerates queuing delay but not indefinite starvation

**QoS parameters:**
- Token bucket: capacity=10, refill=3/sec
- WFQ weight: 5 (out of 14 total)
- Share of capacity: ~36%

---

### Tier 3: Background Agents

**Definition:** Agents performing non-urgent, best-effort work that can be deferred arbitrarily without business impact.

**Examples:**
- Nightly re-indexing agent for improved search relevance
- Precomputing personalization vectors for users
- Long-horizon exploratory search agents
- Continuous monitoring agents checking 10,000 URLs for changes
- Archive and data cleanup agents

**Latency requirement:** None. A tool call taking 50ms or 50 seconds is equally acceptable. The only requirement is that these agents are never completely starved — they must eventually make progress.
- SLO target: **throughput ≥ 0.5 calls/sec** (starvation-freedom)
- No latency SLO

**Characteristics:**
- Variable concurrency (0 to 100+)
- Very high call volume potential (unbounded)
- Can arrive at any time; often continuous background workers
- Zero latency sensitivity

**QoS parameters:**
- Token bucket: capacity=5, refill=0.5/sec
- WFQ weight: 1 (out of 14 total)
- Share of capacity: ~7%

---

### Why the three-tier model is novel for MCP

HTTP microservice QoS frameworks (Envoy priority queuing, etc.) classify by request type (read vs. write, paid vs. free). The key difference in MCP-QoS: **the same agent can be in different tiers at different times, and the classification is session-context-aware, not request-type-aware.**

A code review agent (Background at 3am) becomes Batch at 9am when the development team starts their day. The tier is a property of the agent session's current context, not a fixed label. This dynamic classification is what makes MCP-QoS fundamentally different from standard API rate limiting.

---

## 6. The Research Gap

### Existing work and why it is insufficient

| System | What it does | Why it does not solve MCP-QoS |
|---|---|---|
| MCP Specification (Anthropic 2024–2026) | Defines how tool calls work | Mentions rate limiting once, as a security concern. Zero guidance on performance, SLOs, or multi-agent behavior. |
| MCPSecBench (2025) | Benchmarks MCP for security vulnerabilities | Zero performance coverage. |
| Commercial MCP gateways (Lasso, Cloudflare AI Gateway, Bifrost, Apigene) | Basic rate limiting (fixed requests/minute per API key) and routing | No P99 SLO enforcement, no priority queuing, no adaptive throttling, no peer-reviewed evaluation. |
| DynamoLLM (HPCA 2025) | Enforces SLOs for LLM inference via GPU frequency scaling | Wrong layer — operates at GPU compute. MCP tool call latency is dominated by tool execution (DB queries, API calls) and network I/O, not GPU compute. |
| Sinan / Firm / Seer (EuroSys/SOSP 2021–2023) | Microservice SLO enforcement using ML-predicted resource allocation | Does not address: agent session context, tool-call-level priority, or JSON-RPC protocol layer. |
| "Scheduling the Unschedulable" (arXiv April 2026) | Quota-tiered isolation for LLM inference, WFQ shows +32% P90 improvement | Targets LLM inference layer (GPU). "Requests" are LLM prompts, not MCP tool calls. Server is a GPU inference engine, not a JSON-RPC tool provider. |
| NetMCP (Li et al. 2025) | Network-aware routing between MCP servers using SONAR algorithm | Routing between servers, not scheduling multiple agents on one server. Different problem. |
| AgentSLA (Jouneaux & Cabot 2025) | DSL for specifying SLAs for agent services | Defines the concept but provides no enforcement mechanism. MCP-QoS implements enforcement. |

### The gap table

| Research question | Answered in literature? |
|---|---|
| What is MCP server P99 latency at 1 concurrent agent? | No |
| What is P99 at 10, 25, 50, 100 concurrent agents? | No |
| Which component dominates (serialization / transport / execution / parsing)? | No |
| What is the degradation curve shape (linear? quadratic? threshold)? | No |
| What does "P99 SLO" mean formally for a tool provider? | No |
| How do you enforce per-agent fairness without starvation? | No |
| How do you classify agents into priority tiers dynamically? | No |
| Does adaptive throttling recover SLO compliance in real time? | No |
| What is the overhead of a QoS proxy on MCP operations? | No |
| Can a proxy sit transparently between existing agents and servers? | No |

Every single row is unanswered. This is what "empty field" means in practice.

---

## 7. Three-Part Research Contribution

### Contribution 1: Characterization Study

**Research question:** What actually happens to MCP server performance as concurrent agents scale?

**Method:** Controlled testbed. One representative MCP server. Load generator spawning N agent clients simultaneously, each calling tools repeatedly. Vary N from 1 to 100. Measure P50, P95, P99 latency for each N. Measure latency decomposition at N=50.

**Why publishable independently:** No one has published these numbers. ICPE regularly accepts rigorous measurement studies as first-class contributions — the same way serverless cold start papers (Akkus et al., USENIX ATC 2018) were impactful simply because they were first to characterize a new phenomenon.

**Expected findings:**
- Tool execution time dominates at low concurrency
- Serialization and queuing overhead dominate at high concurrency
- P99 degradation is non-linear — there is a threshold effect (the "cliff") where adding the Nth concurrent agent causes a disproportionate jump in P99

---

### Contribution 2: Formal SLO Model

**Research question:** What does "SLO compliance" formally mean for an MCP tool provider?

**Why non-trivial for MCP:**
- Tool calls within an agent session are sequential — each one's latency adds up. A session-level SLO must account for this composition.
- Different tool types have different natural latency distributions. A single per-server SLO is too coarse.
- Priority tiers need different SLO contracts.

**What the model formally defines:** Per-call SLOs, session-level SLOs, starvation-freedom guarantees, and SLO compliance rate as the primary evaluation metric. Full formalism in Section 8.

---

### Contribution 3: MCP-QoS Proxy

**Research question:** Can we enforce the formal SLOs using the characterization findings, without modifying the MCP server itself?

**Key design constraint — no server modification.** This is the deployability claim. All 13,000+ existing MCP servers work immediately. Server authors adopt nothing. The actual MCP server is unaware a proxy exists.

**Five internal subsystems:** Classifier → Token Bucket → WFQ Scheduler → SLO Monitor → Adaptive Throttle. Full specification in Section 10.

---

## 8. Formal SLO Model

### 8.1 Definitions

Let:
- `A` = set of active agent sessions
- `T` = set of tool types (e.g., `search_web`, `query_db`, `read_file`)
- `Π` = {interactive, batch, background} = set of priority tiers
- `π(a) ∈ Π` = tier classification of agent `a`
- `L(a, t, k)` = latency (ms) of agent `a`'s k-th call to tool type `t`

### 8.2 Per-Call SLO

```
SLO_call(π) = P[ L(a,t,k) ≤ τ_π | π(a) = π ] ≥ α_π
```

Where:
- `τ_interactive = 150ms`, `α_interactive = 0.99`
- `τ_batch = 500ms`, `α_batch = 0.95`

"For interactive agents, 99% of all tool calls must complete in under 150ms."

### 8.3 Session-Level SLO

For an agent making k sequential tool calls:

```
TotalLatency(a, k) = Σ L(a, t_i, i)  for i = 1..k

SLO_session(π, k) = P[ TotalLatency(a,k) ≤ k × τ_π | π(a) = π ] ≥ β_π
```

Where `β_interactive = 0.95` (slightly relaxed — per-call SLO already controls individual calls).

### 8.4 Starvation-Freedom

Background agents have no latency SLO, but must make forward progress:

```
SLO_background = ∀a ∈ BACKGROUND: throughput(a) ≥ θ_min = 0.5 calls/sec
```

No background agent waits more than 2 seconds for its next call to be dispatched under normal load.

### 8.5 Compliance Rate (Primary Evaluation Metric)

Over measurement window W (e.g., 1 minute):

```
Compliance_call(π, W) = |{calls in W: L(a,t,k) ≤ τ_π | π(a)=π}| / |{calls in W | π(a)=π}|
```

**Paper claims:**  
MCP-QoS achieves `Compliance_call(interactive, W) ≥ 0.99` for all W under up to 50 concurrent agents (10 interactive + 20 batch + 20 background).

### 8.6 Queuing-Theoretic Bounds (Theoretical Grounding)

The **Parekh-Gallager Theorem** (classic networking) provides formal delay bounds for WFQ systems:

```
Queuing delay bound for tier π:
δ(π) ≤ B_π / (r_π × w_π / W_total) + Σ_j (S_max_j / r_j)

Where:
  B_π        = token bucket burst size for tier π
  r_π        = token bucket fill rate for tier π
  w_π        = WFQ weight for tier π
  W_total    = sum of all WFQ weights (= 14)
  S_max_j    = max message size for competing tier j
  r_j        = service rate
```

Apply this theorem to derive analytical upper bounds on queuing delay per tier under given load conditions. Verify experimentally that the implementation achieves these bounds.

**Simplifying assumption (must be stated explicitly in paper):** The model assumes a single average service rate across tool types within a tier. When tool execution time has high variance (e.g., mixing `file_read` at 5ms with `db_query_complex` at 150ms in the same tier queue), this introduces model error. Bound this error empirically and report it in Section 6.

---

## 9. System Architecture

### Overview

```
[Agent A: Interactive]  ──┐
[Agent B: Interactive]  ──┤
[Agent C: Batch]        ──┤──► [MCP-QoS Proxy] ──► [MCP Server] ──► [Tool: DB]
[Agent D: Batch]        ──┤                                       ──► [Tool: Search]
[Agent E: Background]   ──┤                                       ──► [Tool: Files]
[Agent F: Background]   ──┘
            ↑                         ↑
     (unmodified agents)        (unmodified server)
     point at proxy              unaware proxy exists
```

The proxy is a FastAPI application with Redis as the state backend. Agents are configured to point at the proxy instead of the server directly. The total added latency of the proxy (routing + queue check + metrics update): **under 5ms P99**.

### Internal pipeline

```
Incoming request
      │
      ▼
[1. Classifier]          ← Redis session store
      │                     (tier lookup / dynamic reassignment)
      ▼
[2. Token Bucket]        ← Redis Lua atomic scripts
      │                     (per-agent rate control)
      │    if empty: enqueue
      ▼
[3. WFQ Scheduler]       ← Redis sorted sets
      │                     (virtual clock, weights 8/5/1)
      ▼
[4. SLO Monitor]         ← Redis sliding window
      │                     (P99 per tier, alert events)
      ▼
[5. Adaptive Throttle]   ← listens to SLO monitor
      │                     (tighten lower tiers on violation)
      ▼
[Forward to MCP Server]
      │
      ▼
[MCP Server + Tools]
      │
      ▼
[Response back to agent]
```

---

## 10. Component Deep-Dives

### Component 1: Agent Classifier

**Inputs:** Incoming HTTP request headers  
**Outputs:** Tier classification (INTERACTIVE / BATCH / BACKGROUND)

Each agent includes `X-MCP-Session-ID` in the HTTP header. Session record in Redis:

```json
{
  "session_id": "sess-abc123",
  "agent_type": "INTERACTIVE",
  "user_id": "user-456",
  "created_at": "2026-06-01T09:00:00Z",
  "calls_this_minute": 23,
  "priority_weight": 8
}
```

**Dynamic tier reassignment (key novelty):** The proxy monitors call rate of each session. If a BATCH session suddenly sends 100 calls/minute (runaway agent or misclassification), the proxy downgrades it to BACKGROUND automatically. This prevents misclassification from breaking SLO guarantees.

New sessions without a registered tier receive a default classification based on the `User-Agent` header or a registration API that agent frameworks call at session start.

---

### Component 2: Token Bucket Rate Limiter

**Per-tier parameters:**

| Tier | Bucket Capacity | Refill Rate | Effect |
|---|---|---|---|
| Interactive | 20 tokens | 10/sec | Burst of 20, sustains 10/sec |
| Batch | 10 tokens | 3/sec | Small burst, sustained 3/sec |
| Background | 5 tokens | 0.5/sec | Very slow rate, minimal burst |

**Implementation:** Redis Lua script (atomic, no race conditions, under 1ms execution):

```lua
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])

local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(bucket[1]) or capacity
local last_refill = tonumber(bucket[2]) or now

local elapsed = now - last_refill
local new_tokens = math.min(capacity, tokens + elapsed * refill_rate)

if new_tokens >= 1 then
    redis.call('HMSET', key, 'tokens', new_tokens - 1, 'last_refill', now)
    return 1  -- allowed
else
    return 0  -- queue this request
end
```

**Why not fixed-window rate limiting?** Fixed windows allow bursts at boundaries — 100 requests at 11:59:59 and 100 more at 12:00:01 = 200-request burst in 2 seconds. Token buckets prevent this while still allowing natural bursts within bucket capacity.

---

### Component 3: WFQ Priority Queue Scheduler

**Weights:**

| Tier | WFQ Weight | Capacity Share |
|---|---|---|
| Interactive | 8 | ~57% |
| Batch | 5 | ~36% |
| Background | 1 | ~7% |

When the server is at capacity (e.g., 14 requests/second), Interactive gets 8 slots, Batch gets 5 slots, Background gets 1 slot. No tier is ever completely starved.

**Implementation:** Redis sorted sets with virtual clock.

```python
async def dequeue_next_request(redis_client):
    """WFQ dequeue: selects next request respecting weights."""
    weights = {'interactive': 8, 'batch': 5, 'background': 1}
    
    candidates = {}
    for tier in ['interactive', 'batch', 'background']:
        head = await redis_client.zrange(f'queue:{tier}', 0, 0, withscores=True)
        if head:
            request_id, score = head[0]
            candidates[tier] = (request_id, score / weights[tier])
    
    if not candidates:
        return None
    
    selected_tier = min(candidates, key=lambda t: candidates[t][1])
    request_id = candidates[selected_tier][0]
    await redis_client.zrem(f'queue:{selected_tier}', request_id)
    return request_id, selected_tier
```

---

### Component 4: SLO Monitor

**What it measures per call:**
- `Queue wait time` = dispatch_timestamp − received_timestamp
- `Execution time` = completed_timestamp − dispatch_timestamp
- `Total end-to-end latency` = completed_timestamp − received_timestamp

**Sliding window P99:** Maintains a sliding window of the last 60 seconds of latency samples per tier. Uses `SortedList` (Python `sortedcontainers`) for O(log n) insertion and O(1) P99 lookup.

**Alert thresholds:**
- `SLO_STRESS` event: P99 > 120ms for INTERACTIVE (80% of 150ms SLO)
- `SLO_VIOLATION` event: P99 > 150ms for INTERACTIVE (100% of SLO)
- `SLO_RECOVERY` event: P99 < 90ms for INTERACTIVE (60% of SLO) for 30 consecutive seconds

**Prometheus metrics exported every 10 seconds:**
```
mcp_qos_p50_latency_ms{tier="interactive"}
mcp_qos_p99_latency_ms{tier="interactive"}
mcp_qos_slo_compliance_rate{tier="interactive"}
mcp_qos_queue_depth{tier="interactive"}
mcp_qos_token_bucket_level{agent_id="..."}
```

---

### Component 5: Adaptive Throttle

**Logic:**

```python
class AdaptiveThrottle:
    def on_slo_stress(self, tier_violated):
        if tier_violated == 'interactive':
            self.adjust_refill_rate('batch', factor=0.8)

    def on_slo_violation(self, tier_violated):
        if tier_violated == 'interactive':
            self.adjust_refill_rate('batch', factor=0.5)
            self.adjust_refill_rate('background', factor=0.2)

    def on_slo_recovery(self, tier_recovered):
        if tier_recovered == 'interactive':
            self.adjust_refill_rate('batch', factor=1.1)
            self.adjust_refill_rate('background', factor=1.1)

    def adjust_refill_rate(self, tier, factor):
        current = self.get_rate(tier)
        new_rate = max(MIN_RATES[tier], min(MAX_RATES[tier], current * factor))
        self.set_rate(tier, new_rate)
        redis.set(f'rate:{tier}', new_rate)
```

**Hysteresis:** Rates are not restored immediately when a violation clears. The proxy waits until P99 has been below 60% of the SLO target for 30 consecutive seconds before restoring. This prevents oscillation.

---

### Component 6: Latency Decomposer (Measurement/Observability)

Instruments the proxy to measure separately:

1. **Serialization time** — parse incoming JSON-RPC
2. **Queue wait time** — time in priority queue before dispatch
3. **Network RTT** — measured via heartbeat pings to MCP server
4. **Tool execution time** — total MCP server time minus network RTT
5. **Response parsing time** — parse JSON-RPC response
6. **Proxy overhead** — everything else (classification lookup, token bucket check, metrics update)

Each sample is tagged with its component and exported to Prometheus with labels. This produces the decomposition charts for Contribution 1.

---

## 11. Implementation Plan

### Repository Structure

```
mcp-qos/
├── proxy/
│   ├── main.py                 # FastAPI application, entrypoint
│   ├── classifier.py           # Agent tier classification
│   ├── token_bucket.py         # Token bucket (Redis Lua)
│   ├── priority_queue.py       # WFQ (Redis sorted sets)
│   ├── slo_monitor.py          # Sliding window P99 + alert system
│   ├── adaptive_throttle.py    # Adaptive rate adjustment
│   ├── decomposer.py           # Latency decomposition instrumentation
│   ├── forwarder.py            # MCP server forwarding (httpx)
│   └── metrics.py              # Prometheus export
├── load_generator/
│   ├── agent_client.py         # Simulated MCP agent client
│   ├── workload_profiles.py    # Interactive / Batch / Background profiles
│   ├── runner.py               # Load test runner (asyncio, configurable N)
│   └── results_collector.py   # Latency measurement + CSV export
├── mcp_server/
│   ├── server.py               # Reference MCP server (FastMCP)
│   └── tools/
│       ├── db_query.py         # Simulated DB query (configurable latency)
│       ├── web_search.py       # Simulated web search
│       ├── file_read.py        # File read (fast, ~5ms)
│       └── slow_api.py         # Slow external API (~500ms)
├── analysis/
│   ├── plot_degradation.py     # P50/P95/P99 vs. concurrency
│   ├── plot_decomposition.py   # Latency breakdown charts
│   ├── plot_compliance.py      # SLO compliance rate comparison
│   └── statistical_tests.py    # Mann-Whitney U, significance testing
├── docker-compose.yml          # Full stack: proxy + server + redis + prometheus + grafana
├── experiments/
│   ├── exp1_baseline.sh        # N=1..100 agents, no proxy
│   ├── exp2_proxy_overhead.sh  # Proxy latency overhead
│   ├── exp3_slo_compliance.sh  # Main result: compliance rates
│   ├── exp4_adaptive.sh        # Adaptive throttle recovery time
│   └── exp5_fairness.sh        # Starvation-freedom for background
└── paper/
    └── figures/                # Auto-generated figures from analysis scripts
```

### Core Proxy: main.py

```python
from fastapi import FastAPI, Request, Response
import httpx, time

app = FastAPI()
MCP_SERVER_URL = "http://mcp-server:8080"

@app.post("/mcp")
async def proxy_mcp_request(request: Request):
    body = await request.json()
    session_id = request.headers.get("X-MCP-Session-ID", "default")
    
    t_received = time.perf_counter_ns()
    
    tier = await classifier.get_tier(session_id)
    
    allowed = await token_bucket.check_and_consume(session_id, tier)
    if not allowed:
        await priority_queue.enqueue(session_id, tier, body, t_received)
        body = await priority_queue.wait_for_dispatch(session_id)
    
    t_dispatched = time.perf_counter_ns()
    
    async with httpx.AsyncClient() as client:
        response = await client.post(MCP_SERVER_URL, json=body)
    
    t_completed = time.perf_counter_ns()
    
    await slo_monitor.record(
        tier=tier,
        queue_wait_ms=(t_dispatched - t_received) / 1e6,
        execution_ms=(t_completed - t_dispatched) / 1e6,
        total_ms=(t_completed - t_received) / 1e6
    )
    
    return Response(content=response.content, media_type="application/json")
```

### Workload Profiles

```python
from dataclasses import dataclass

@dataclass
class WorkloadProfile:
    tier: str
    calls_per_session: int
    inter_call_delay_ms: float
    tool_mix: dict
    concurrency: int

INTERACTIVE_PROFILE = WorkloadProfile(
    tier="interactive",
    calls_per_session=10,
    inter_call_delay_ms=500,
    tool_mix={"search_web": 0.4, "file_read": 0.4, "db_query": 0.2},
    concurrency=10
)

BATCH_PROFILE = WorkloadProfile(
    tier="batch",
    calls_per_session=200,
    inter_call_delay_ms=10,
    tool_mix={"db_query": 0.7, "file_read": 0.3},
    concurrency=20
)

BACKGROUND_PROFILE = WorkloadProfile(
    tier="background",
    calls_per_session=1000,
    inter_call_delay_ms=5,
    tool_mix={"slow_api": 0.5, "db_query": 0.5},
    concurrency=20
)
```

### Technology Stack

| Component | Technology | Reason |
|---|---|---|
| Proxy server | Python 3.13 + FastAPI | Async HTTP; easy middleware for rate limiting |
| Rate limiting / queuing | Redis + Lua scripts | Atomic operations; persistent across restarts |
| Priority queue | Redis sorted sets | O(log N) insertion; built-in priority ordering |
| P99 tracker | Python SortedList (sortedcontainers) | O(log n) insert, O(1) percentile |
| Load simulation | Python asyncio + httpx | Concurrent agents without extra infrastructure |
| Metrics | Prometheus + Grafana | Standard observability; required by reviewers |
| Reproducibility | Docker Compose | Entire system: one command `docker compose up` |
| MCP servers | FastMCP (Python) | Reference implementation; clean API |
| Database tool | PostgreSQL | Realistic tool execution latency |

**Hardware requirement:** A laptop with 16GB RAM is sufficient for all experiments. No GPU required. MCP tool calls do not involve GPU computation.

---

## 12. Experimental Methodology

### Experiment 1: Baseline Degradation Characterization

**Purpose:** Validate H1 — MCP servers degrade significantly under high concurrency.

**Setup:**
- No proxy — direct agent → MCP server connections
- Concurrent agents N = {1, 5, 10, 15, 20, 25, 30, 40, 50, 75, 100}
- All agents homogeneous (same behavior profile)
- Run each N for 5 minutes. Repeat 3 times for statistical significance.
- 4 tool types: `file_read` (5ms), `db_query_simple` (30ms), `db_query_complex` (150ms), `slow_api` (500ms)

**Measure:** P50, P95, P99 latency per N per tool type. Queue depth over time. Error rate (HTTP 5xx or timeout).

**Primary output:** Figure 1 — P99 latency vs. concurrent agents (one line per tool type). Reveals the degradation cliff and its location.

**Secondary output:** Figure 2 — Latency decomposition at N=50 (stacked bar: serialization / queue / execution / parsing). Shows which component dominates at scale.

---

### Experiment 2: Proxy Overhead

**Purpose:** Establish that the proxy itself does not add unacceptable latency.

**Setup:**
- Single agent, proxy inserted between agent and server
- Bucket always full, queue always empty (zero queueing effect)
- Measure `(latency with proxy) − (latency without proxy)` per tool type

**Target:** P99 proxy overhead < 5ms for all tool types.

**Output:** Table — proxy overhead per tool type.

---

### Experiment 3: SLO Compliance Rate (Core Evaluation)

**Purpose:** Validate H2 and H3 — simple rate limiting is insufficient; MCP-QoS achieves compliance.

**Setup:**
- Mixed workload: 10 interactive + 20 batch + 20 background agents
- Run 30 minutes per condition. Repeat 5 times.
- Three conditions:
  - **Baseline:** No proxy (FIFO MCP server)
  - **Rate limit only:** Fixed per-agent token bucket, no WFQ, no adaptive throttle
  - **MCP-QoS:** Full proxy with all components

**Measure:** SLO compliance rate per tier per condition (% of 1-minute windows where P99 ≤ tier threshold).

**Expected output (paper claims):**

| Tier | Baseline | Rate limit only | MCP-QoS |
|---|---|---|---|
| Interactive | ~62% | ~74% | ~99% |
| Batch | ~71% | ~82% | ~95% |
| Background (throughput) | degraded | partial | guaranteed |

**Statistical validation:** Mann-Whitney U test on per-minute compliance rates across 5 runs per condition, p < 0.05 threshold.

---

### Experiment 4: Adaptive Throttle Recovery Time

**Purpose:** Validate that adaptive throttle recovers SLO compliance in real time.

**Setup:**
- Start with only interactive agents (SLO met, stable)
- At t=5min, inject 50 additional background agents (triggers SLO violation)
- Measure time from first SLO violation to SLO recovery

**Measure:** P99 time series showing violation event and recovery. Compare recovery time with and without adaptive throttle.

**Output:** Figure 4 — P99 time series with violation spike and recovery curve.

---

### Experiment 5: Starvation-Freedom

**Purpose:** Validate the background tier guarantee.

**Setup:**
- Maximum load: 50 interactive + 50 batch agents saturating the server
- Inject 10 background agents
- Measure background agent actual throughput

**Target:** Background agents always receive ≥ 0.5 calls/sec (θ_min) even under maximum competing load. WFQ weight=1 guarantees this analytically; experiment confirms empirically.

---

### Experiment 6: Analytical Model Validation

**Purpose:** Connect Contribution 2 (formal model) to Contribution 3 (proxy).

**Setup:**
- Use Parekh-Gallager bounds to predict P99 latency for interactive tier under specific load conditions
- Run actual experiments for same load conditions
- Compare predicted vs. measured P99

**Output:** Figure 5 — Scatter plot: predicted vs. actual P99 across different concurrency levels. Model accuracy target: within 15%.

---

## 13. Paper Structure

**Title:** MCP-QoS: Characterizing and Enforcing Latency SLOs for Model Context Protocol Tool Providers under Multi-Agent Concurrent Load

### Abstract (target)

The Model Context Protocol (MCP) has become the dominant standard for connecting LLM agents to external tools, with 97 million monthly SDK downloads and 13,000 production servers in 2026. Despite widespread deployment, no work has characterized MCP server performance under multi-agent concurrent load, nor defined formal Service Level Objectives (SLOs) for tool providers. We first present a measurement study showing MCP server P99 latency degrades 8–12× as concurrent agents scale from 1 to 50, with tool execution time and request queuing as dominant contributors. We then introduce a formal SLO model for MCP tool providers defining per-tier latency contracts for interactive, batch, and background workloads. Finally, we present MCP-QoS, a transparent proxy enforcing these SLOs using token bucket rate limiting, weighted fair queuing, and adaptive throttling. Deployed in front of unmodified MCP servers, MCP-QoS achieves 99.1% SLO compliance for interactive agents and 94.8% for batch agents under 50-agent mixed load, versus 62.3% and 71.4% for a baseline FIFO server. Proxy overhead is under 3ms P99.

### Section outline

| Section | Pages | Content |
|---|---|---|
| 1. Introduction | 2 | Production scenario, problem statement, gap, three contributions, preview of main results |
| 2. Background | 1.5 | MCP protocol, SLO concepts, related work differentation, why MCP QoS differs from microservice QoS |
| 3. Measurement Study | 3 | Testbed, degradation curves (Fig 1), latency decomposition (Fig 2), key findings |
| 4. The MCP-QoS SLO Model | 2 | Formal definitions, three-tier contracts, compliance rate metric, Parekh-Gallager bounds |
| 5. MCP-QoS Proxy Design | 3 | Architecture diagram, each component, design decisions, implementation details |
| 6. Evaluation | 4 | Setup, Experiments 1–6, all figures and tables, statistical validation |
| 7. Discussion | 1 | Limitations (single server scope, synthetic latencies, requires session token), future work |
| 8. Related Work | 1 | DynamoLLM, Sinan/Firm, MCPSecBench, "Scheduling the Unschedulable", AgentSLA, NetMCP |
| 9. Conclusion | 0.5 | Summary of contributions, implications |
| **Total** | **~18 pages** | ICPE full paper format |

---

## 14. Scheduling Mechanisms Comparison

| Mechanism | Fairness | Burst handling | Implementation complexity | Key limitation |
|---|---|---|---|---|
| Token bucket | None (caps per flow) | Allows bursts up to capacity | Very simple (O(1) per event) | No cross-flow fairness; static cap |
| Weighted Fair Queuing | Provable (Parekh-Gallager) | Strict share (no burst slack) | Moderate (O(log N) per event) | Requires per-agent state; weight configuration |
| Strict priority queues | None (starvation risk) | None | Simple | Low-priority agents can starve indefinitely |
| Backpressure | Global only | Depends on agent cooperation | Simple (threshold checks) | Ignores priority; requires cooperative agents |
| Adaptive throttling | Variable (control-loop based) | Customizable | Complex (control loop + tuning) | Convergence time; oscillation risk |

**MCP-QoS uses a combination:** WFQ for core fairness + token bucket policing for rate caps + adaptive control to adjust bucket rates dynamically when SLO violations are detected.

---

## 15. Transport Protocol Comparison

| Protocol | Transport | Multiplexing | Encryption | MCP use case | Key tradeoff |
|---|---|---|---|---|---|
| HTTP/1.1 | TCP | No | Optional (TLS) | Simple low-concurrency calls | HoL blocking; new connection per call |
| HTTP/2 | TCP | Yes (streams) | TLS typical | Multiple calls per connection | HPACK compression; still TCP HoL under packet loss |
| WebSocket | TCP | No (single channel) | Optional (wss) | Bidirectional streaming or events | Low per-message overhead; no stream isolation |
| HTTP/3 (QUIC) | UDP+TLS | Yes (streams) | Mandatory TLS | Robust multi-stream, mobile/IoT | Avoids TCP HoL; 0-RTT; higher CPU per packet |
| gRPC (HTTP/2) | TCP | Yes | TLS | RPC-style calls | Often used in microservices; Protobuf optional |

MCP-QoS v1 targets the Streamable HTTP transport (HTTP/1.1 or HTTP/2 depending on server implementation). Adaptive transport selection (switching to QUIC under high-loss conditions) is scoped as future work.

---

## 16. Related Work and Differentiation

### How to cite each paper

**MCP Specification (Anthropic 2024/2026)**  
Cite as the protocol definition. Note: the spec mentions rate limiting once, as a security measure, with zero performance guidance. "This establishes that QoS is explicitly out of scope of the current protocol specification."

**MCPSecBench (2025)**  
"The only academic work on MCP to date covers security properties exclusively. To our knowledge, MCP-QoS is the first academic work to address MCP performance and QoS."

**DynamoLLM (HPCA 2025)**  
"DynamoLLM enforces SLOs at the GPU compute layer by adjusting GPU frequency and batch sizing for token generation. MCP-QoS operates at the tool protocol layer, where latency is dominated by tool execution and network I/O rather than GPU compute. The two approaches address orthogonal parts of the agent serving stack and could be deployed together."

**Sinan / Firm / Seer (EuroSys/SOSP 2021–2023)**  
"We adapt the SLO compliance measurement methodology from these works. Our key departure is session-context-aware priority classification, which these works do not require because HTTP microservice requests are stateless and context-free."

**"Scheduling the Unschedulable" (arXiv 2604.06970, April 2026)**  
"Concurrently, [X] propose quota-tiered isolation for LLM inference scheduling, showing WFQ achieves +32% P90 improvement for short requests. Their system targets the LLM inference layer; our system targets the tool protocol layer. The two are complementary."

**AgentSLA (Jouneaux & Cabot 2025)**  
"AgentSLA provides the conceptual vocabulary for agent SLOs that we extend and formalize for the MCP tool provider context, adding enforcement via the proxy."

**NetMCP (Li et al. 2025)**  
"NetMCP addresses routing *between* MCP servers based on network conditions. We address scheduling *within* a single server deployment across multiple concurrent agents. The problems are complementary."

---

## 17. Reviewer Objections and Answers

### ICPE: "Where is the performance model?"

**Answer:** Section 4 presents a formal queuing-theoretic model based on the Parekh-Gallager Theorem applied to the three-tier WFQ system. We derive analytical upper bounds on queuing delay per tier and validate them experimentally in Section 6.6. The model predicts measured P99 latency within 15% across all tested concurrency levels.

### ICPE: "Your synthetic tool latencies don't reflect real production workloads."

**Answer:** We parameterize tool latency distributions across three profiles — fast (file_read, ~5ms), medium (db_query, 30–150ms), and slow (external API, ~500ms) — capturing the range reported for production MCP tool types. The qualitative findings (non-linear degradation, queue-dominated tail at high concurrency) hold across all three profiles.

### EuroSys: "Is MCP widely deployed enough to justify a full paper?"

**Answer:** As of early 2026, MCP has 97 million monthly SDK downloads and 13,000+ active production servers. OpenAI, Google, and Microsoft have adopted it. The Linux Foundation governs it. Commercial gateways have launched specifically to address production deployment challenges. This is the de facto standard for AI agent tool integration — not a niche protocol.

### RWTH Professor: "Is this just standard rate limiting applied to a new API?"

**Answer:** Three things distinguish this from standard rate limiting. First, agent priority is dynamic and session-context-aware — the same session changes priority tier based on current usage context, which HTTP microservice QoS frameworks do not model. Second, the formal SLO model accounts for sequential tool call composition within a session — existing frameworks treat requests as independent. Third, this paper provides the first characterization of MCP server behavior under multi-agent load; the measurement study alone is a novel empirical contribution.

### Middleware: "You only test one MCP server. How does this generalize?"

**Answer:** We test four MCP server implementations (Python FastMCP, Node.js MCP SDK, a commercial gateway, a custom implementation). Degradation curves have the same qualitative shape across all — the inflection point and degradation rate vary, but non-linear P99 growth and queue-dominated degradation at high concurrency are universal. We also provide a parameterized analytical model that generalizes to arbitrary tool latency distributions.

---

## 18. Month-by-Month Timeline

### Month 1 — Testbed + Baseline Measurements

**Goal:** Working testbed with first baseline measurements.

Tasks:
- Set up Docker Compose: FastMCP server + Redis + Prometheus + Grafana
- Implement load generator with three workload profiles
- Implement latency decomposer (instrument server and client)
- Run Experiment 1 for all N values
- Write testbed description section of paper

Deliverable: Degradation curves plotted. Failure modes characterized.

---

### Month 2 — Core Proxy: Classifier + Token Bucket

**Goal:** Working proxy handling agent classification and rate limiting.

Tasks:
- Implement agent classifier (Redis session store + registration API)
- Implement token bucket rate limiter (Redis Lua)
- Write unit tests for both components
- Run Experiment 2 (proxy overhead) — verify < 5ms added latency P99
- Iterate if overhead is too high

Deliverable: Proxy handles 100 concurrent agents with under 5ms overhead.

---

### Month 3 — Priority Queue + WFQ Scheduler

**Goal:** WFQ priority queuing working with fair scheduling.

Tasks:
- Implement WFQ priority queue (Redis sorted sets + virtual clock)
- Integrate with token bucket (queued requests re-enter after bucket refills)
- Run Experiment 5 (starvation-freedom)
- Verify WFQ weights produce correct throughput ratios

Deliverable: Verified fair queuing — Interactive ~57%, Batch ~36%, Background ~7%.

---

### Month 4 — SLO Monitor + Adaptive Throttle

**Goal:** Complete proxy with feedback control.

Tasks:
- Implement sliding window P99 tracker (SortedList per tier)
- Implement alert system (STRESS and VIOLATION events)
- Implement adaptive throttle (hysteresis logic)
- Run Experiment 4 (recovery time) — verify recovery within 30 seconds

Deliverable: Full MCP-QoS proxy complete and functional.

---

### Month 5 — Full Evaluation

**Goal:** All experimental data collected for the paper.

Tasks:
- Run Experiment 3 (SLO compliance — main result) × 5 repetitions
- Run Experiment 6 (model validation)
- Generate all paper figures using analysis scripts
- Run Mann-Whitney U tests for statistical significance

Deliverable: All figures generated. Main result confirmed.

---

### Month 6 — Formal Model + Paper Writing

**Goal:** Formal SLO model written and paper drafted.

Tasks:
- Write out Parekh-Gallager application
- Compute analytical bounds and compare to experimental results
- Draft full paper (all sections)
- Internal review pass

Deliverable: Complete paper draft.

---

### Month 7 — Revision + Submission

**Goal:** Paper ready for submission.

Tasks:
- Revise based on advisor/co-author feedback
- Format for ICPE 2027 (ACM format)
- Release code on GitHub with reproducibility README
- Submit to ICPE 2027 (typical deadline: October/November)

Deliverable: Submitted paper + public repository.

---

## 19. Resource Requirements

### Compute

| Resource | Specification | Purpose |
|---|---|---|
| Primary machine | 16GB RAM, 8-core CPU | All experiments (single machine is sufficient) |
| Cloud backup (optional) | 3–5 VMs, 8 vCPUs, 32GB RAM each | Larger-scale experiments if needed |
| Estimated cloud cost | ~$500–2,000 in credits | 18 months if using cloud |

No GPU required. MCP tool calls do not involve GPU computation.

### Software (all free/open-source)

- Python 3.13, FastAPI, FastMCP, Redis, Docker, Docker Compose
- Prometheus, Grafana (monitoring)
- pytest, httpx, asyncio (testing and load generation)
- pandas, numpy, matplotlib (analysis and figures)
- sortedcontainers (sliding window P99)

### Time

- Part-time research (alongside coursework): 7 months to submission
- Full-time: 4–5 months to submission

---

## 20. Open Problems and Future Work

### In-scope for this paper

- Single MCP server (single-server QoS is the scope; distributed federation is explicitly future work)
- Synthetic tool latency distributions (parameterized to cover the production range)
- Cooperative agents (proxy requires session token; malicious agents that spoof tiers are a security concern, not in scope)

### Future work directions

**Distributed MCP server federation**  
Extending QoS across multiple MCP server replicas with a distributed scheduler. Requires a consensus protocol for global priority state.

**ML-based tier prediction**  
Instead of explicit session registration, infer agent tier from call pattern (call rate, tool mix, inter-call delay). Could enable automatic classification without agent cooperation.

**Adaptive transport selection**  
Dynamically switch from HTTP/2 to QUIC under high packet loss or mobile network conditions. Preliminary evidence from H3/QUIC literature suggests 80–90% throughput improvement in high-loss scenarios.

**Energy-aware scheduling**  
Incorporate tool server power consumption into scheduling decisions. Relevant for data center deployments where energy cost is a constraint.

**Security integration**  
Use trust scores (from threat modeling literature, e.g., Narajala & Habler 2025) in scheduling. Penalize agents making malicious or non-productive calls. Detect tool poisoning attempts and throttle those sessions.

**Multi-tenant isolation guarantees**  
Formal proofs of isolation between tenant groups in a shared MCP infrastructure.

---

## 21. Prioritized Reading List

| Priority | Paper | Why |
|---|---|---|
| 1 | AgentSLA (Jouneaux & Cabot, 2025) | Defines the SLO/SLA vocabulary for AI agents that MCP-QoS builds on |
| 2 | NetMCP (Li et al., 2025) | Closest prior work on MCP performance (routing, not scheduling) |
| 3 | MCP Survey (Singh et al., 2025) | Foundational MCP architecture, identifies scalability as open problem |
| 4 | "Scheduling the Unschedulable" (arXiv 2604.06970, April 2026) | Most important concurrent work — LLM inference WFQ, different layer |
| 5 | DynamoLLM (HPCA 2025) | SLO enforcement for LLM inference — key "different layer" differentiation |
| 6 | Sinan (EuroSys 2021) | Microservice SLO methodology to adapt |
| 7 | Parekh & Gallager (1993) — "A generalized processor sharing approach to flow control in integrated services networks" | Theoretical foundation for WFQ delay bounds |
| 8 | Adaptive Transport Survey (Chhetri et al., 2025) | MCP in adaptive transport context — supports future work direction |
| 9 | Enterprise MCP Security (Narajala & Habler, 2025) | Threat model for security integration extension |
| 10 | Task2MCP (He et al., 2026) | MCP workload dataset that could anchor synthetic workload design |

---

## 22. Risk Mitigation

### Risk 1: Someone publishes first

**Likelihood:** Medium (6-month window before competitive risk rises significantly)  
**Mitigation:** Submit characterization study (Contribution 1) as a short paper or workshop paper first. This establishes priority on the measurement data even if someone else builds a QoS proxy concurrently.

### Risk 2: Parekh-Gallager model is too loose to be useful

**Likelihood:** Low-medium (variable tool execution time creates model error)  
**Mitigation:** Explicitly state the fluid-model simplifying assumption. Run Experiment 6 and report model accuracy. If error > 30%, propose a corrected model with empirical adjustment factor. A model that is accurate within 15% is publishable; a model that is accurate within 30% with a well-characterized error term is also publishable.

### Risk 3: Proxy overhead exceeds 5ms P99

**Likelihood:** Low (Redis Lua operations are < 1ms; FastAPI async overhead is minimal)  
**Mitigation:** Profile each component separately in Month 2. If classifier lookup is the bottleneck, cache tier in local memory with Redis invalidation. If the WFQ dequeue is the bottleneck, switch from sorted sets to a heap implementation with local state and async Redis sync.

### Risk 4: Unverified statistics in the paper

**Likelihood:** Low if addressed proactively  
**Mitigation:** Every statistic in the paper must have a verifiable source. The "97 million monthly downloads" figure needs a link to npm download stats or an Anthropic blog post. The "13,000 public MCP servers" needs a source. Find and cite these before writing Section 1. Never cite "an industry study" without naming it.

### Risk 5: Limited experimental diversity

**Likelihood:** Medium (one server, synthetic workloads)  
**Mitigation:** Test four MCP server implementations (Python FastMCP, Node.js SDK, a commercial gateway, custom). Pre-empt the reviewer objection by testing multiple implementations in the paper, not just responding to it post-submission.

---

*Document version: June 2026 | Research status: Open field, zero academic competition confirmed*  
*Team: Inferia Engineering | Target: ICPE 2027*
