# MCP-QoS — Core Novelty (strong + genuinely non-existing only)

> This file contains **only** contributions that are *both* (a) strong enough to anchor a paper and (b) verified to not already exist in the literature as of June 2026.
> Everything scooped, known, or weak has been removed — see the exclusion list at the bottom.
> Verification basis: two deep-research rounds + a **targeted scoop-check (June 2026)** against arXiv + vendor sources (full detail in `MCP-QoS_Research_Assessment.md`).

---

## SCOOP-CHECK RESULTS (June 2026) — read this first

A focused search was run *specifically to kill CN1 and CN2*. Outcome:

> **EPISTEMIC STATUS (important).** "Did not find a scooping paper" ≠ "no scooping paper exists." None of the claims below are *proven* novel — they *appear open based on the MCP, agent-serving, and inference-serving literature reviewed to date*. This was reinforced when a later search found the **Rutgers paper (arXiv 2511.07426)** that the first scoop pass missed. Treat every "appears open" as conditional and re-check before submission.

- **CN1 APPEARS OPEN (~70–80% confidence).** The inference-serving SLO literature (SCORPIO, Niyama/QoServe, PolyServe, SLOs-Serve, "A Tale of Two Scales") stays *inside the inference layer*; no reviewed work does cross-layer *agent-stack* attribution. **Caveat:** scope CN1 tightly to *cross-layer placement (MCP-tool vs API vs scale-out) with the shared tool backend* — the generic "schedule vs scale" question is already studied inside inference serving. **Not** claimed as "proven novel."
- **CN2 DOWNGRADED ★★★★ → ★★★.** Its building blocks are now occupied: (a) MCP **tool annotations** (`read-only/destructive/idempotent/open-world`) are a **standard protocol feature since 2025-03-26** — reading effect class is not novel; (b) **MCPProxy** already reads them at the proxy layer (routing/security); (c) **Atomix** (2602.14849) already does effect-aware contention isolation (for *correctness*); (d) **CONCUR** (2601.22705) does shared-resource admission control; (e) **Semantic Scheduling** (2506.12204) does cost-from-content. **Surviving sliver:** effect+cost+backend-aware scheduling for the *latency-SLO objective specifically* (distinct from correctness/security/routing/KV-cache uses) — defensible but now a *supporting mechanism*, not a co-headline.

**Bottom line:** CN1 is the single strong, scoop-resistant headline. CN2/CN3/CN4/CN5 are MCP-specific supporting substance.

---

## TIER 1 — The headline novelties (strong, uncontested, scoop-resistant)

### CN1 — Cross-layer QoS attribution: *where should agent QoS actually live?*
**What it is.** A controlled, head-to-head measurement of how much end-to-end agent **session-SLO attainment** you buy by enforcing QoS at the **MCP-tool layer** vs the **LLM-API layer** vs simply **scaling out** — under a fixed resource budget.

**Why it does not exist.** Every layer has its own scheduler in isolation — GPU (Justitia, DynamoLLM), LLM-API (HiveMind, PROSERVE, Scheduling-the-Unschedulable), MCP routing (NetMCP). **No one has compared the layers against each other for end-to-end SLO.** The field built schedulers; nobody asked which one to use.

**Closest prior art → your delta.** HiveMind (2604.17111) optimizes the API layer only; Justitia (2510.17015) the GPU layer only. *Delta: the first cross-layer comparison, with the shared tool backend as a measured node none of them model.*

**Proof (one experiment).** Full-factorial harness `{MCP-proxy on/off} × {HiveMind on/off} × {scale-out K}`; output = a layer×regime heatmap of session-SLO attainment.

**Why it's scoop-resistant.** It's a *question answered by a testbed*, not a mechanism. A competitor can re-implement a scheduler in a weekend; they cannot cheaply reproduce a three-layer comparison rig. **This is the strongest thing in the project.**

**Scope tightly (scoop-check caveat).** The inference-serving community already studies "schedule vs scale" *within* the inference layer ("A Tale of Two Scales" 2407.14843, Niyama, PolyServe). CN1 must be framed as *cross-layer placement across the agent stack (MCP-tool vs API vs scale-out) with the shared tool backend as a measured node* — not as the generic scheduling-vs-scaling question, which is taken.

**Strength: ★★★★★ · Scoop-resistance: ★★★★★ (survived the scoop-check)**

---

### CN2 — Payload-semantic, effect- & backend-aware MCP scheduling
**What it is.** A scheduler that *reads the typed JSON-RPC tool call before dispatch* and uses three things an opaque scheduler cannot see:
1. **Effect class** — `read_file` (idempotent → deferrable/retry-safe/coalescable) vs `write_db`/`send_email` (effectful → protect, never dedup).
2. **Cost class** — predicted from arguments/history (`LIMIT 10` vs full scan).
3. **Shared downstream backend** — 40 agents across 12 MCP instances may still hit **one Postgres**; schedule to protect *that*, not just the protocol.

**Why it does not exist.** HiveMind and every API-layer proxy treat requests to one provider as **fungible tokens** — they are structurally blind to call semantics and to the shared backend. Caching works (ToolFusion, Cortex/Asteria) read the payload but only to *cache*, not to *schedule*.

**Closest prior art → your delta.** ToolFusion/Cortex (payload→caching), Speculative Tool Execution 2603.18897 (payload→speculation), HiveMind (opaque scheduling). *Delta: payload semantics + effect class + shared-backend awareness used to drive the **scheduler/admission** decision.*

**Proof (one experiment).** Same MCP workload under FIFO vs opaque-QoS (HiveMind-style) vs payload-semantic proxy; metric = session-SLO **and** backend overload avoided **and** effectful-call p99 preserved.

**Why it's (still partly) defensible.** The capability is *only possible because MCP calls are typed and effectful*. **But the scoop-check found the raw materials are now occupied** — so the novelty is NOT "the proxy can read effect class" (MCP annotations make that standard; MCPProxy already does it) and NOT "handle effect-aware contention" (Atomix does it for correctness; CONCUR for KV cache). **The only surviving sliver:** using effect + cost + shared-*non-LLM*-backend awareness to drive **latency-SLO scheduling specifically** — a different objective from every adjacent work.

**Mandatory positioning (or this claim dies):**
- vs **MCP tool annotations / MCPProxy** → they use effect class for *routing/security confirmation*; we use it for *latency-SLO scheduling*.
- vs **Atomix (2602.14849)** → it isolates contending effects for *transactional correctness*; we schedule for *tail-latency SLO*.
- vs **CONCUR (2601.22705)** → it protects the *KV cache*; we protect an *external tool backend (Postgres/API)*.
- vs **Semantic Scheduling (2506.12204)** → cost-from-content at the *inference layer*; ours at the *tool-protocol layer*.

**Strength: ★★★☆☆ (downgraded by scoop-check) · Scoop-resistance: ★★★☆☆**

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
| First MCP characterization / degradation curves | **Rutgers: "Network and Systems Performance Characterization of MCP-Enabled LLM Agents" (arXiv:2511.07426)** — academic measurement of MCP token/cost/latency/success; **kills even the "first peer-reviewed" rescue**. Also TM Dev Lab + digitalapplied (industry). Only the *multi-agent shared-server contention / P99-vs-N / decomposition* sliver remains, and it is supporting (CN5), not a headline |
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

## New competitors found by the June-2026 scoop-check (must cite)

| Work | ID | Threatens | Why it doesn't fully scoop |
|---|---|---|---|
| MCPProxy tool-annotation routing | mcpproxy.app (Mar 2026) | CN2 | uses effect annotations for *routing/security*, not latency-SLO scheduling |
| Atomix: Transactional Tool Use | arXiv:2602.14849 | CN2 | *correctness/isolation* objective, not QoS; not MCP-proxy-layer |
| CONCUR: Congestion-Based Concurrency Control | arXiv:2601.22705 | CN2 | protects *KV cache*, not an external tool backend |
| Semantic Scheduling for LLM Inference | arXiv:2506.12204 | CN2 | cost-from-content at the *inference* layer |
| A Tale of Two Scales (horizontal vs vertical) | arXiv:2407.14843 | CN1 | scheduling-vs-scaling *within inference*, not cross-layer agent stack |
| Niyama/QoServe, PolyServe, SLOs-Serve, SCORPIO | various | CN1 | multi-SLO serving *within inference*, no cross-layer attribution |
| MCP tool annotations (read-only/destructive/idempotent/open-world) | MCP spec 2025-03-26 | CN2 | makes "effect class" a *standard protocol field*, not a derived novelty |
| **Rutgers: Network & Systems Perf. Characterization of MCP-Enabled LLM Agents** | arXiv:2511.07426 | CN5 / characterization | academic MCP perf measurement (token/cost/latency/success); single-agent overhead, *not* multi-agent shared-server contention |
| QWin: Enforcing Tail Latency SLO at Shared Storage Backend | arXiv:2106.09206 | CN2 / CN3 | "protect a shared backend's tail SLO" is known in storage systems (pre-agents) |
| A Measurement Study of MCP Ecosystem | arXiv:2509.25292 | characterization | ecosystem crawl, not performance under load |

**Revised verdict after scoop-check (hedged):** the project *appears* to have **one** likely-open headline (**CN1**, ~70–80%) and a set of MCP-specific supporting claims (CN2 ★★★ ~60–70%, CN3 ~70–80%, CN4, CN5). The broad "first characterization" framing is **dead** (Rutgers 2511.07426). Build CN1 first; position CN2 carefully against the works above or demote it to a design detail. **Re-run this scoop-check immediately before submission — it is a snapshot, not a proof of novelty.**
