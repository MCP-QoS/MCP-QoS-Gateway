# MCP-QoS — Core Novelty (strong + genuinely non-existing only)

> This file contains **only** contributions that are *both* (a) strong enough to anchor a paper and (b) verified to not already exist in the literature as of June 2026.
> Everything scooped, known, or weak has been removed — see the exclusion list at the bottom.
> Verification basis: two deep-research rounds against arXiv + vendor sources (full detail in `MCP-QoS_Research_Assessment.md`).

---

## TIER 1 — The headline novelties (strong, uncontested, scoop-resistant)

### CN1 — Cross-layer QoS attribution: *where should agent QoS actually live?*
**What it is.** A controlled, head-to-head measurement of how much end-to-end agent **session-SLO attainment** you buy by enforcing QoS at the **MCP-tool layer** vs the **LLM-API layer** vs simply **scaling out** — under a fixed resource budget.

**Why it does not exist.** Every layer has its own scheduler in isolation — GPU (Justitia, DynamoLLM), LLM-API (HiveMind, PROSERVE, Scheduling-the-Unschedulable), MCP routing (NetMCP). **No one has compared the layers against each other for end-to-end SLO.** The field built schedulers; nobody asked which one to use.

**Closest prior art → your delta.** HiveMind (2604.17111) optimizes the API layer only; Justitia (2510.17015) the GPU layer only. *Delta: the first cross-layer comparison, with the shared tool backend as a measured node none of them model.*

**Proof (one experiment).** Full-factorial harness `{MCP-proxy on/off} × {HiveMind on/off} × {scale-out K}`; output = a layer×regime heatmap of session-SLO attainment.

**Why it's scoop-resistant.** It's a *question answered by a testbed*, not a mechanism. A competitor can re-implement a scheduler in a weekend; they cannot cheaply reproduce a three-layer comparison rig. **This is the strongest thing in the project.**

**Strength: ★★★★★ · Scoop-resistance: ★★★★★**

---

### CN2 — Payload-semantic, effect- & backend-aware MCP scheduling
**What it is.** A scheduler that *reads the typed JSON-RPC tool call before dispatch* and uses three things an opaque scheduler cannot see:
1. **Effect class** — `read_file` (idempotent → deferrable/retry-safe/coalescable) vs `write_db`/`send_email` (effectful → protect, never dedup).
2. **Cost class** — predicted from arguments/history (`LIMIT 10` vs full scan).
3. **Shared downstream backend** — 40 agents across 12 MCP instances may still hit **one Postgres**; schedule to protect *that*, not just the protocol.

**Why it does not exist.** HiveMind and every API-layer proxy treat requests to one provider as **fungible tokens** — they are structurally blind to call semantics and to the shared backend. Caching works (ToolFusion, Cortex/Asteria) read the payload but only to *cache*, not to *schedule*.

**Closest prior art → your delta.** ToolFusion/Cortex (payload→caching), Speculative Tool Execution 2603.18897 (payload→speculation), HiveMind (opaque scheduling). *Delta: payload semantics + effect class + shared-backend awareness used to drive the **scheduler/admission** decision.*

**Proof (one experiment).** Same MCP workload under FIFO vs opaque-QoS (HiveMind-style) vs payload-semantic proxy; metric = session-SLO **and** backend overload avoided **and** effectful-call p99 preserved.

**Why it's defensible.** The capability is *only possible because MCP calls are typed and effectful* — it cannot be ported to the homogeneous LLM-API layer. This is the genuinely "MCP-only" mechanism.

**Strength: ★★★★☆ · Scoop-resistance: ★★★★☆**

---

## TIER 2 — Strong-enough supporting novelty (genuinely uncontested)

### CN3 — Contention migration under the stateless spec
**What it is.** Measure + model where the bottleneck **moves** as MCP servers go stateless (2026-07-28 spec) and scale out behind a round-robin LB over a **fixed shared backend**.

**Why it does not exist.** The stateless spec is weeks old. The implicit assumption ("statelessness → horizontal scaling solves contention") has **never been tested**. Hypothesis: scale-out doesn't remove contention, it *relocates* it from the MCP server to the shared tool backend, with a measurable knee.

**Proof.** Scale instances K=1..8 over one Postgres; chart bottleneck location + locate the knee where scale-out stops helping.

**Why it matters.** It's the honest companion to CN1 — *"and here's where the bottleneck goes when you just add instances."* Pairs into the headline rather than standing alone.

**Strength: ★★★☆☆ · Scoop-resistance: ★★★★☆ (timely, unowned)**

---

## TIER 3 — Minor but genuinely yours and uncontested (keep as supporting claims, not headlines)

### CN4 — Dynamic, session-context-aware tier classification *(your original idea #2)*
The **same agent** changes priority tier over its lifetime (interactive at 9am, background at 3am); the proxy reclassifies live from call-pattern context. **Not found anywhere** — PROSERVE uses only *static* client priority. Genuinely novel, but a small twist on dynamic priority. **Use it as the policy that makes CN2 concrete, not as a standalone claim.**
**Strength: ★★☆☆☆ · Uncontested: ✔**

### CN5 — Per-component latency decomposition of MCP calls *(your original idea #5)*
A controlled breakdown of `serialize | queue | backend-exec | parse` per MCP call. **No academic per-component MCP breakdown exists** (TM Dev Lab measures latency *by implementation language*, not by component). Real but incremental — it's a *method/figure* contribution that supports CN1/CN2, not a headline.
**Strength: ★★☆☆☆ · Uncontested: ✔ (academically)**

---

## The clean contribution set (what the paper actually claims)

> **Headline:** *Where should agent QoS live (CN1), and what can an MCP-layer scheduler do that an API-layer scheduler structurally cannot (CN2)?*
> **Supported by:** contention migration under stateless scale-out (CN3), enabled by dynamic session-context tiering (CN4) and per-component decomposition (CN5).

That is the entire defensible novelty surface. Two strong, scoop-resistant claims (CN1, CN2); one timely supporting result (CN3); two minor original contributions that make them concrete (CN4, CN5).

---

## Explicitly EXCLUDED (do not claim as novel — verified scooped/known/weak)

| Removed claim | Killed by |
|---|---|
| First MCP characterization / degradation curves | TM Dev Lab + digitalapplied (industry, but published) → rescue only as "first *peer-reviewed mixed-tier*" |
| Transparent QoS proxy, no server mod | HiveMind 2604.17111 + commercial gateways |
| WFQ + Parekh–Gallager at tool layer | Justitia 2510.17015 |
| Formal SLO model for agents | AgentSLA 2511.02885 (only *session-composition* sliver survives, folded into CN2/CN5) |
| Token bucket / priority queue / adaptive throttle | textbook (30+ yrs) |
| Global retry-storm / metastable coordination | HiveMind + mcp-backpressure |
| Semantic coalescing / dedup of tool calls | ToolFusion + Cortex/Asteria 2509.17360 |
| Online agent call-graph / critical-path scheduling | From-Agent-Loops 2604.11378, Astraea 2512.14142, HexAGenT 2605.16637 |
| Reliability compounding (session success = p^n) | Lusser's law (1950s) |
| Joint latency×success session SLO | mostly Lusser's law; keep only as a *model section*, not a novelty |
| Adaptive transport selection (HTTP/2↔QUIC↔WS) | large existing networking field; thin/risky for MCP |
| Three-tier agent model | standard QoS tiering (only the *dynamic* part = CN4 is new) |
