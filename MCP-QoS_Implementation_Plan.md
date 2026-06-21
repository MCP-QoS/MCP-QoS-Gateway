# MCP-QoS — Consolidated Research & Implementation Plan

> **Single source of truth.** This document absorbs the prior research assessment, novelty analysis, scoop-checks, and build plan into one file.
> **Verdict:** PIVOT — from "a novel MCP QoS framework" (overclaimed, largely scooped) to a **measurement-and-model study** anchored on one open research question.
> **Spine:** *Where should agent QoS live (CN1), and what can an MCP-layer scheduler do that an API-layer scheduler structurally cannot (CN2)?* The proxy is an **instrument**, not the contribution.
> **Recommended title:** *Where Should Agent QoS Live? Cross-Layer SLO Attribution for Model Context Protocol Tool Serving under Multi-Agent Load.*
> **Targets:** workshop short paper (priority flag) → ICPE (primary) / Middleware (secondary). Not EuroSys/ASPLOS/ATC (mechanism novelty isn't there).

> ### EPISTEMIC STATUS — read first
> "Did not find a scooping paper" ≠ "no scooping paper exists." Nothing here is *proven* novel; claims *appear open based on the literature reviewed to date*. This was reinforced when a later search found **Rutgers arXiv:2511.07426**, which an earlier scoop pass missed. Every "appears open" is conditional. **Re-run the scoop-check (§16) immediately before submission.**

---

## Table of Contents
1. [Why this pivot (the honest verdict)](#1-why-this-pivot)
2. [Novelty position — what is and isn't claimed](#2-novelty-position)
3. [Competitive landscape (verified)](#3-competitive-landscape)
4. [Research questions, hypotheses, novelty map](#4-research-questions)
5. [System architecture](#5-system-architecture)
6. [Component specifications](#6-component-specifications)
7. [Formal models](#7-formal-models)
8. [Experiment plan](#8-experiment-plan)
9. [Technology stack](#9-technology-stack)
10. [Repository structure](#10-repository-structure)
11. [Phase-by-phase plan with gates](#11-phases)
12. [Statistical & reproducibility methodology](#12-statistics)
13. [Risk register](#13-risk-register)
14. [Resource requirements](#14-resources)
15. [Go / No-Go gates](#15-go-no-go)
16. [Pre-submission scoop-check & paper assembly](#16-pre-submission)
17. [Verified source index](#17-sources)

---

## 1. Why this pivot

The original documents claimed MCP-QoS was "first to characterize MCP under load," had "zero academic competition," and offered a "novel QoS framework." All three are false, verified against live sources:

- **First characterization → dead.** Rutgers *"Network and Systems Performance Characterization of MCP-Enabled LLM Agents"* (arXiv:2511.07426) is an academic MCP performance measurement (token/cost/latency/success across 9 LLMs). Industry benchmarks (TM Dev Lab; digitalapplied 100-server study) already publish P50–P99 under concurrency. This kills even the "first *peer-reviewed*" rescue.
- **Zero competition → dead.** HiveMind (2604.17111) is a transparent QoS proxy with admission/backpressure/priority/retry at <3ms — the API-layer twin of the proposed proxy. Justitia (2510.17015) does WFQ + bounded delay for LLM agents. PROSERVE (2512.12928) does multi-priority SLO scheduling. Scheduling-the-Unschedulable (2604.06970) does client-side allocation/ordering/overload against a black box.
- **Novel mechanisms → dead.** Token bucket, WFQ, Parekh–Gallager, adaptive throttle, transparent proxy, semantic coalescing, retry coordination, reliability compounding — all known or scooped (see §2 exclusions).

**What survives** is not a mechanism but a *question* (CN1) plus MCP-specific supporting substance. A measurement study is also the hardest thing to scoop, because it requires building and running the testbed.

---

## 2. Novelty position

### 2.1 What is claimed (ranked, hedged)

| ID | Claim | One-line | Strength | Confidence open | Role |
|---|---|---|---|---|---|
| **CN1** | Cross-layer QoS attribution | *Where should agent QoS live — MCP layer vs API layer vs scale-out — for end-to-end session SLO?* | ★★★★★ | **~70–80%** | **Headline** |
| **CN2** | Payload-semantic, effect- & backend-aware scheduling | scheduler reads typed JSON-RPC (effect/cost class) and protects the shared *non-LLM* backend, for the *latency-SLO objective specifically* | ★★★☆☆ | **~60–70%** | Supporting mechanism |
| **CN3** | Contention migration under stateless spec | does stateless scale-out remove contention or relocate it to the shared backend? | ★★★☆☆ | **~70–80% (in MCP)** | Supporting result |
| **CN4** | Dynamic session-context tiering | the same agent changes tier over its lifetime; reclassified live | ★★☆☆☆ | open | Enabler |
| **CN5** | Per-component latency decomposition | serialize/queue/backend-exec/parse breakdown per MCP call | ★★☆☆☆ | open (academically) | Method/figure |

**Plain statement for the paper:** *CN1 appears open based on the MCP, agent-serving, and inference-serving literature reviewed to date; it is not claimed as proven novel.*

### 2.2 What is NOT claimed (verified scooped/known — do not reclaim)

| Removed claim | Killed by |
|---|---|
| First MCP characterization / degradation curves | **Rutgers 2511.07426** (academic) + TM Dev Lab + digitalapplied (industry). Only the *multi-agent shared-server contention / P99-vs-N / decomposition* sliver remains → CN5 support |
| Transparent QoS proxy, no server mod | HiveMind 2604.17111 + commercial gateways (Bifrost/Tyk/Kong/Cloudflare/MintMCP) |
| WFQ + Parekh–Gallager at tool layer | Justitia 2510.17015 |
| Formal SLO model for agents | AgentSLA 2511.02885 (only *session-composition* sliver survives, folded into CN5) |
| Token bucket / priority queue / adaptive throttle | textbook, 30+ yrs |
| Global retry-storm / metastable coordination | HiveMind + mcp-backpressure (GitHub) |
| Semantic coalescing / dedup of tool calls | Cortex/Asteria 2509.17360 + ToolFusion |
| Online agent call-graph / critical-path scheduling | From-Agent-Loops 2604.11378, Astraea 2512.14142, HexAGenT 2605.16637 |
| Reliability compounding (session success = p^n) | Lusser's law (1950s); ReliabilityBench 2601.06112 |
| Joint latency×success session SLO | mostly Lusser's law; keep only as a model section, not a novelty |
| "Effect class" awareness alone | MCP tool annotations (read-only/destructive/idempotent/open-world), spec 2025-03-26; MCPProxy already reads them |
| Effect-aware contention handling | Atomix 2602.14849 (for correctness); CONCUR 2601.22705 (for KV cache) |
| Protect shared backend tail SLO | QWin 2106.09206 (storage systems, pre-agents) |
| Adaptive transport (HTTP/2↔QUIC↔WS) | large existing networking field; thin/risky for MCP |
| Three-tier agent model | standard QoS tiering (only the *dynamic* part = CN4 is new) |

### 2.3 Mandatory positioning for CN2 (or drop it to a design detail)
- vs **MCP tool annotations / MCPProxy** → they use effect class for *routing/security*; we use it for *latency-SLO scheduling*.
- vs **Atomix (2602.14849)** → it isolates contending effects for *transactional correctness*; we schedule for *tail-latency SLO*.
- vs **CONCUR (2601.22705)** → it protects the *KV cache*; we protect an *external tool backend (Postgres/API)*.
- vs **QWin (2106.09206)** → storage-backend tail SLO without agents/effect semantics; ours is MCP, effect-aware, multi-agent.
- vs **Semantic Scheduling (2506.12204)** → cost-from-content at the *inference* layer; ours at the *tool-protocol* layer.

---

## 3. Competitive landscape

All rows verified to exist (IDs in §17).

| Work | Layer | What it does | Why it doesn't fully cover this project |
|---|---|---|---|
| Rutgers 2511.07426 | MCP (host) | academic perf characterization (token/cost/latency/success) | single-agent overhead, not multi-agent shared-server contention / cross-layer |
| HiveMind 2604.17111 | LLM-API gateway | transparent proxy: admission/backpressure/priority/retry, <3ms | no MCP, no SLO model, no characterization, opaque requests |
| Justitia 2510.17015 | GPU (vLLM) | virtual-time fair queuing + bounded delay | GPU layer, not tool protocol |
| PROSERVE 2512.12928 | LLM serving | multi-priority SLO, service-gain max | static priority, token layer |
| Scheduling-the-Unschedulable 2604.06970 | client/black-box | adaptive DRR + ordering + overload | LLM prompts, not MCP tool calls |
| AgentSLA 2511.02885 | spec/DSL | SLO/SLA model for agents | no enforcement, no session composition |
| NetMCP 2510.13467 | MCP routing | SONAR semantic+network routing | routing *between* servers, not scheduling *within* |
| Atomix 2602.14849 | agent tool runtime | progress-aware transactions | correctness/isolation, not QoS |
| CONCUR 2601.22705 | agentic batch inference | congestion-based concurrency control | protects KV cache, not external backend |
| QWin 2106.09206 | storage | tail-latency SLO at shared backend | storage, pre-agents, no effect semantics |
| Cortex/Asteria 2509.17360, ToolFusion | agent tools | semantic caching / coalescing | caching, not scheduling |
| From-Agent-Loops 2604.11378, Astraea 2512.14142, HexAGenT 2605.16637 | agent execution | DAG / workflow-aware scheduling | inference/execution layer, not MCP-tool QoS |
| TM Dev Lab; digitalapplied | MCP (industry) | perf by impl; reliability by concurrency | not peer-reviewed; single-server; not mixed-tier |
| Niyama/QoServe, PolyServe, SLOs-Serve, SCORPIO, "A Tale of Two Scales" 2407.14843 | LLM inference | multi-SLO serving; horizontal vs vertical scaling | all *within* inference layer; no cross-layer agent-stack attribution |

---

## 4. Research questions

| RQ | Question | Hypothesis | Novelty | If wrong |
|---|---|---|---|---|
| **RQ1** | How do P50/P95/P99 + success degrade for a *shared* MCP server as N=1..100 mixed-tier agents scale, and which component dominates the tail? | non-linear P99 with a cliff; queue+backend dominate at high N | CN5 | boring/linear → still a (negative) result |
| **RQ2** | Given a fixed budget, does QoS at the **MCP-tool layer**, **LLM-API layer** (HiveMind), or **scale-out** buy the most end-to-end **session-SLO**? | the winner depends on where the bottleneck sits; tool-layer wins when the shared backend is contended | **CN1 (headline)** | "scale-out always wins" → reframe as *when scheduling is unnecessary* |
| **RQ3** | Can a payload-semantic scheduler (effect+cost+backend-aware) beat an opaque scheduler (HiveMind-style) + FIFO on the same MCP workload? | yes: defer/coalesce idempotent reads, protect writes + the shared backend | CN2 | prediction weak → fall back to historical EWMA; report accuracy |
| **RQ4** | Under the stateless spec, where does the bottleneck move as MCP instances scale over a fixed backend? | contention migrates MCP server → shared backend; scale-out has a knee | CN3 | no migration → bound the regime where it holds |
| **RQ5** | Does an enforceable joint latency×success session SLO (effect-aware retry) raise attainment without inflating effectful-call latency? | yes for read-heavy; bounded for write-heavy | CN4/model | marginal → report honestly; model still a section |

---

## 5. System architecture

The testbed *is* the contribution. Five planes, fully instrumented.

```
 ┌──────────────────────────── MEASUREMENT / TRACE PLANE ─────────────────────────────┐
 │  per-stage ns timestamps → trace store (Parquet) → analysis (pandas) → figures      │
 └─────────────────────────────────────────────────────────────────────────────────────┘
        ▲ taps        ▲ taps              ▲ taps                 ▲ taps          ▲ taps
 ┌────────────┐  ┌──────────────┐  ┌───────────────────────────────────┐  ┌──────────┐  ┌───────────────┐
 │ LOAD GEN   │  │ API-LAYER    │  │        MCP-QoS PROXY (instrument)   │  │ MCP SVRS │  │ SHARED BACKEND│
 │ N agents,  │─▶│ COMPARATOR   │─▶│ 1 Payload-semantic classifier       │─▶│ stateless│─▶│ ONE Postgres  │
 │ tiers,     │  │ (HiveMind,   │  │   (tier+cost-class+effect-class)     │  │ ≥3 impls │  │ + ONE rate-   │
 │ sessions   │  │  MIT, opt.)  │  │ 2 Token bucket (Redis Lua)           │  │ Py/Go/Node│  │ limited API   │
 └────────────┘  └──────────────┘  │ 3 TRUE WFQ (virtual-time / WF2Q+)    │  │ N replicas│  │  stub         │
                                    │ 4 Backend-aware admission (semaphore │  └──────────┘  └───────────────┘
                                    │   per shared backend, util target)   │      ▲ round-robin LB
                                    │ 5 SLO monitor (p99 + success + sess.)│      │ stateless: any req→any inst
                                    │ 6 Adaptive throttle (hysteresis)     │
                                    │ 7 Effect-aware retry/coalesce        │
                                    └──────────────────────────────────────┘
   CN1 knobs (full factorial): {MCP-proxy on/off} × {API-comparator on/off} × {scale-out K instances}
```

**Commitments that distinguish this from the old plan:**
1. **Shared backend is a first-class node** (one Postgres + one rate-limited API stub behind *all* MCP instances) — where CN3's migrated contention lands and what CN2 protects.
2. **Stateless spec (2026-07-28):** no `Mcp-Session-Id`; classifier uses `X-Agent-Tier` header + rate/pattern fallback; proxy fronts a round-robin LB over N stateless instances. (Client must inject the header → the "no client modification" claim is dropped.)
3. **HiveMind (MIT) as the real API-layer comparator** for CN1 — honest, not a strawman.
4. **True WFQ (WF2Q+), not DRR** — so any delay-bound statement is internally consistent (no DRR/Parekh mismatch).

---

## 6. Component specifications

### 6.1 Payload-Semantic Classifier (CN2)
**In:** raw JSON-RPC (`method`, `params.name`, `params.arguments`) + `X-Agent-Tier`. **Out:** `(tier, cost_class, effect_class, backend_id, dedup_key)`.
- **Tier:** from header; fallback = call-rate EWMA (downgrade runaway sessions) → realizes **CN4**.
- **Effect class** (prefer MCP tool annotations where present, else infer): `READ` (idempotent → deferrable/retry-safe/coalescable) · `WRITE` (effectful → protect, never dedup, retry only with idempotency key) · `EXTERNAL` (paid/rate-limited) · `STREAM` (separate lane).
- **Cost class** = `f(static tool profile, argument features, historical EWMA[(tool, arg-signature)])`; 3 buckets S/M/L with online correction. **Honest fallback:** if argument-based accuracy < 70%, use pure per-tool EWMA and report it.
- **backend_id:** which shared backend the tool hits (enables backend-aware admission).
- **dedup_key:** hash of `(tool, normalized_args)` for single-flight coalescing of in-flight identical READs (cite ToolFusion/Cortex; our use is scheduling-integrated).

### 6.2 Token Bucket — Redis Lua (known; policing layer under WFQ). Per-tier `(capacity, refill)`, atomic. Not claimed novel.

### 6.3 TRUE WFQ Scheduler (WF2Q+) — virtual start/finish times; dequeue min virtual finish time; per-tier weights `w_π` derived from SLO targets via §7, not hand-picked. Redis sorted set on virtual finish time.

### 6.4 Backend-Aware Admission (CN2/CN3) — per shared backend, a concurrency limiter (semaphore `c_b`) sized to keep utilization below the measured knee (`ρ*≈0.7`); when a backend's queue rises, throttle only the tier/cost-class hitting *that* backend. This is what lets the proxy "protect the DB" — invisible to a homogeneous-endpoint proxy (HiveMind).

### 6.5 SLO Monitor — sliding 60s window per `(tier, cost_class)`; `SortedList` O(log n)/O(1); tracks p50/p95/p99 latency **and** success rate **and** session-success; emits STRESS/VIOLATION/RECOVERY.

### 6.6 Adaptive Throttle (hysteresis) — known mechanism; on interactive VIOLATION tighten lower-tier refill, restore after p99<60% SLO for 30s. Included for baseline parity with HiveMind; not claimed novel.

### 6.7 Effect-Aware Retry / Coalesce (CN4 enabler) — READ failures → bounded retry with a **global** budget (avoid retry-storm; cite HiveMind) + single-flight; WRITE failures → retry only with idempotency key, else surface. This lifts session-success `p` without inflating effectful-call latency.

### 6.8 Latency Decomposer (CN5) — per request: `serialize | classify+schedule (proxy overhead) | queue wait | network RTT | backend exec | parse`; RTT via heartbeat; backend exec = server-reported − RTT → Figure F2.

### 6.9 Load Generator — agents emit **sessions** = ordered tool-call sequences (call k+1 may depend on k; we do NOT claim DAG-scheduling novelty — cite From-Agent-Loops 2604.11378). Profiles: INTERACTIVE (10 calls, bursty, read-heavy), BATCH (200, db-heavy), BACKGROUND (1000, external-API-heavy). Arrival Poisson + bursty; N∈{1,5,10,15,20,25,30,40,50,75,100}. asyncio+httpx, with k6/Go fallback if the generator becomes the bottleneck.

### 6.10 Reference MCP Servers (≥3, stateless) — FastMCP/Python, Node SDK, Go; all stateless (2026-07-28), all pointing at the shared Postgres + API stub. Tools: `file_read (~5ms)`, `db_query_simple (~30ms)`, `db_query_complex (~150ms)`, `slow_api (~500ms)`, `write_record (effectful)`.

---

## 7. Formal models

**7.1 Per-call SLO.** `P[L ≤ τ_π | tier=π, cost=c] ≥ α_π`; `τ_interactive=150ms, α=0.99; τ_batch=500ms, α=0.95`.

**7.2 WFQ delay bound (true WFQ only).** For backlogged tier π with leaky-bucket `(σ_π, ρ_π)` arrivals, total rate R, `r_π = R·w_π/Σw_j`:
`D_π ≤ σ_π/r_π + L_max/r_π + L_max/R`. Weights chosen so the bound meets `τ_π`. Validated in E6 with a reported error term (target <15%; <30% + correction acceptable). *Not claimed novel (Justitia); used only for internal consistency / sanity.*

**7.3 Joint latency×success session SLO (model section, not a novelty).**
```
P_success(s) = Π_{i=1..k} p_i                 # Lusser's law (KNOWN)
P_latency(s) = P[ Σ L_i ≤ B_s ]
SLO_session(π) = P[ session meets BOTH ] ≥ β_π
```
Effect-aware retry raises `p_i` for READ calls only; predicts attainable `β_π` vs read-fraction and retry budget.

**7.4 Backend contention model (CN3).** Each shared backend ≈ M/G/1 (or M/M/c) with rate μ_b; as instances K↑ over fixed μ_b, end-to-end p99 is lower-bounded by backend queueing once `Σλ → μ_b·ρ*`. Predicts the **knee** where scale-out stops helping — measured in E7.

---

## 8. Experiment plan

| Exp | RQ / Novelty | Setup | Metrics | Success criterion | Figure |
|---|---|---|---|---|---|
| **E1** Baseline characterization | RQ1 / CN5 | direct agent→server, N=1..100, ≥3 impls, no proxy | p50/p95/p99, success, queue depth, errors | reproduce Rutgers/TM Dev Lab/digitalapplied ranges, then extend to mixed-tier | F1, F2 |
| **E2** Proxy overhead | gate | single agent, bucket full, queue empty | (with−without) per tool | p99 overhead < 5ms (HiveMind shows feasible) | T1 |
| **E3** Cross-layer attribution | **RQ2 / CN1** | factorial {MCP-proxy}×{HiveMind}×{scale-out K}, fixed budget | end-to-end session-SLO attainment | identify which layer wins in which regime; interesting even if scale-out wins | **F3 (headline)** |
| **E4** Payload-semantic vs opaque | RQ3 / CN2 | same MCP load: FIFO vs opaque-QoS vs payload-semantic | session-SLO, backend util, effectful p99, $ cost | payload-semantic ≥ opaque on session-SLO **and** lower backend overload | F4 |
| **E5** Joint session SLO | RQ5 / CN4 | read-heavy vs write-heavy, retry on/off | P_success, P_latency, joint | joint ↑ for read-heavy w/o effectful p99 inflation | F5 |
| **E6** Model validation | model | predict p99 (7.2) & β (7.3) vs measured | predicted−measured | within 15% (or <30%+correction) | F6 |
| **E7** Contention migration | **RQ4 / CN3** | scale K=1..8 over fixed Postgres | bottleneck location, knee | demonstrate migration + locate knee | F7 |
| **E8** Starvation-freedom | fairness | 50 int+50 batch saturating; +10 background | background throughput | ≥ θ_min=0.5 calls/s always | T2 |

Each experiment: 3–5 repetitions, randomized order, fixed seeds, 95% CIs.

---

## 9. Technology stack

| Concern | Choice | Rationale |
|---|---|---|
| Proxy | Python 3.13 + FastAPI, **Go fallback gate** | fast dev; port hot path if E2 fails (TM Dev Lab shows Python ceiling) |
| Scheduler | true WFQ (WF2Q+) | internal consistency with §7 |
| State | Redis (Lua bucket, sorted-set WFQ) | atomic, fast |
| Percentiles | `sortedcontainers.SortedList` | O(log n)/O(1) |
| Shared backend | PostgreSQL + rate-limited API stub | the real contended resource (CN2/CN3) |
| API comparator | HiveMind (MIT) | honest CN1 arm |
| MCP servers | FastMCP (Py), Node SDK, Go | ≥3 impls, stateless |
| Load gen | asyncio+httpx → k6/Go fallback | avoid generator bottleneck |
| Metrics/traces | Prometheus + Grafana; Parquet + pandas | standard |
| Repro | Docker Compose (one command) | artifact badge |
| Stats | scipy (Mann–Whitney U, bootstrap CIs) | significance |

No GPU (LLM inference modeled as parameterized delay/cost; real GPU-layer arm = future work, stated).

---

## 10. Repository structure

```
mcp-qos/
├── proxy/  (main.py, classifier.py, cost_model.py, token_bucket.py, wfq.py,
│            backend_admission.py, slo_monitor.py, adaptive_throttle.py,
│            retry_coalesce.py, decomposer.py, forwarder.py)
├── comparators/hivemind/                 # vendored MIT HiveMind (E3 API-layer arm)
├── backends/ (postgres/, api_stub/)       # the shared contended resources
├── mcp_servers/ (fastmcp_py/, node_sdk/, go_server/)   # ≥3 stateless impls
├── load_generator/ (sessions.py, profiles.py, runner.py)
├── analysis/ (plot_degradation, plot_decomposition, plot_crosslayer,
│              plot_payload_vs_opaque, plot_session_slo, plot_model_validation,
│              plot_migration, stats.py)
├── experiments/ (e1..e8 scripts, pinned configs, seeds)
├── docker-compose.yml                     # proxy+comparator+3 servers+redis+postgres+api_stub+prom+grafana
├── paper/figures/
└── README.md                              # one-command reproduce
```

---

## 11. Phases

> Part-time calendar; full-time ≈ 0.6×. Each phase ends in a hard gate that can trigger a pivot.

**Phase 0 — Setup & Spec Alignment (wk 1–2).** Read 2026-07-28 spec; boot Compose skeleton; vendor HiveMind; confirm stateless any-req→any-instance flow through the LB. **Gate G0:** stateless round-trip proxy→LB→server→Postgres works. *Risk: spec ambiguity → fall back to 2025-11-25 + migration section.*

**Phase 1 — Testbed + Honest Baseline (wk 2–5).** Decomposer + load gen + 3 servers + shared backend; run **E1**. **Gate G1 (credibility):** reproduce a known industry/Rutgers range before any novelty claim; if not, the method is wrong — stop and fix.

**Phase 2 — Proxy Core + Payload-Semantic Classifier (wk 5–9).** Classifier (tier/cost/effect/backend/dedup), token bucket, forwarder; **E2**; log cost-model accuracy. **Gate G2 (perf):** p99 overhead < 5ms; if Python fails → port hot path to Go *now*.

**Phase 3 — True WFQ + Backend-Aware Admission + Model (wk 9–13).** WF2Q+; per-backend semaphore; effect-aware retry/coalesce; write §7; derive weights from SLOs. **Gate G3 (model honesty):** weight ratios match design (E8); bound non-vacuous on a smoke test.

**Phase 4 — Cross-Layer Harness + Hard Experiments (wk 13–19).** Wire factorial {MCP-proxy × HiveMind × scale-out}; run **E3 (CN1)**, **E4 (CN2)**, **E5 (CN4)**, **E7 (CN3)**. **Gate G4 (science):** the cross-layer result is interesting in *every* branch — incl. "scale-out dominates" (→ reframe as *when scheduling is unnecessary*). No single outcome kills the paper.

**Phase 5 — Validation, Write-up, Artifact (wk 19–28).** **E6**; generate all figures from scripts; Mann–Whitney + bootstrap CIs; write with honest positioning (§2, §3); package artifact. **Gate G5 (submission):** every stat cited; every "first" scoped to "first peer-reviewed" or dropped; **scoop-check re-run (§16)**; artifact reproduces F1–F7 from `docker compose up`.

```mermaid
gantt
    title MCP-QoS (28 weeks, part-time)
    dateFormat YYYY-MM-DD
    section Setup
    Phase 0 Spec+Stack      :p0, 2026-07-01, 14d
    section Measure
    Phase 1 Baseline+Decomp :p1, after p0, 21d
    section Build
    Phase 2 Proxy+Classifier:p2, after p1, 28d
    Phase 3 WFQ+Backend+Model:p3, after p2, 28d
    section Science
    Phase 4 Cross-layer Exps:p4, after p3, 42d
    section Write
    Phase 5 Validate+Write  :p5, after p4, 63d
```

---

## 12. Statistics & reproducibility
- 3–5 repetitions/condition; randomized order; recorded seeds.
- Significance: Mann–Whitney U on per-minute compliance (non-normal); **bootstrap 95% CIs** on all percentiles.
- Effect size: Cliff's delta alongside p-values.
- Sensitivity: vary tool-latency profiles, read/write mix, weights — show qualitative invariance.
- Reproducibility: pinned lockfiles, seeded workloads, `docker compose up` reproduces every figure; traces released as Parquet; target ACM "Reproduced" badge.

---

## 13. Risk register

| # | Risk | L | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Someone extends HiveMind to MCP first | Med | High | Lead with CN1 cross-layer + CN3 migration (measurement, hard to scoop); submit workshop short paper early for priority |
| R2 | Python proxy overhead > 5ms at N=100 | Med | High | G2 gate → port hot path to Go/Rust; HiveMind proves <3ms achievable |
| R3 | Cost-from-arguments prediction inaccurate | Med | Med | Fall back to per-tool EWMA; report accuracy; CN2 still holds via effect-class + backend-awareness |
| R4 | QoS shows no benefit vs scale-out (E3) | Med | Med→High | **Designed-in**: reframe as "when scheduling is unnecessary"; the *attribution* is the contribution either way |
| R5 | WFQ bound too loose under bursty load | Low-Med | Med | Report empirical correction factor; <30%+correction is publishable |
| R6 | No contention migration (E7) | Low | Med | Bound the regime; negative result still informs the stateless-spec community |
| R7 | Stateless spec changes again | Low | Med | Scope to a named spec date; header-based, spec-version-agnostic classifier |
| R8 | CN1/CN2 scooped by an unseen paper | **Med** | High | **Re-run §16 scoop-check before submission**; CN1 is hedged, not claimed proven; measurement is the fallback value |
| R9 | Single shared-backend too simple | Low | Med | Test Postgres + API stub (two backend types); multi-backend = future work |

---

## 14. Resources
- **Machines:** clean CN1 isolation wants 3 VMs (8 vCPU / 16–32 GB): (a) load gen + comparator, (b) proxy + servers, (c) Postgres + api_stub + Redis + Prometheus. A single 16 GB laptop suffices for E1/E2/E4/E5 but not clean CN1.
- **Cloud:** ~$300–1,500 credits over 6 months. **No GPU.**
- **Software:** all open-source (FastAPI, Redis, Postgres, FastMCP, Node/Go MCP SDKs, HiveMind, Prometheus/Grafana, k6, scipy/pandas, Docker).
- **Lean track:** if VMs are tight, do **CN2+CN3** first (E1,E2,E4,E5,E7) on one machine; add the CN1 cross-layer arm later when VMs are available.

---

## 15. Go / No-Go gates

| Gate | Question | No-Go action |
|---|---|---|
| G0 | Stateless round-trip works? | Fall back to 2025-11-25 spec + migration section |
| G1 | Reproduce a known MCP perf result? | Stop; fix measurement before any novelty claim |
| G2 | Proxy overhead < 5ms? | Port hot path to Go; else scope to lower N |
| G3 | WFQ weights + bound behave? | Drop the bound, keep empirical results |
| G4 | Cross-layer result interesting in all branches? | (Designed yes) reframe to "when QoS is unnecessary" |
| G5 | Every stat cited, "first" scoped, scoop-check re-run, artifact reproduces? | Delay one cycle; do not ship overclaims |

---

## 16. Pre-submission scoop-check & paper assembly

**Re-run before submitting (a scoop-check is a snapshot, not a proof):** search arXiv + ICPE/Middleware/EuroSys/USENIX/ASPLOS/NSDI/SIGCOMM for, at minimum:
- `cross-layer SLO/QoS attribution agent stack tool vs API vs scale-out`
- `MCP QoS / scheduling / SLO proxy multi-agent`
- `effect-aware / payload-aware tool-call scheduling shared backend latency SLO`
- `stateless MCP contention scale-out backend bottleneck`
If a direct scooping paper appears, **demote the affected claim and lean on the measurement** (still hard to scoop).

**Figure manifest:**

| Fig/Tab | From | Shows | Carries |
|---|---|---|---|
| F1 | E1 | p50/p95/p99 + success vs N, per impl | CN5 |
| F2 | E1 | latency decomposition @N=50 | CN5 |
| **F3** | **E3** | **cross-layer SLO attainment heatmap (layer × regime)** | **CN1** |
| F4 | E4 | payload-semantic vs opaque vs FIFO | CN2 |
| F5 | E5 | joint session-SLO, retry on/off | CN4 |
| F6 | E6 | predicted vs measured (p99 + β) | model |
| F7 | E7 | bottleneck location vs K (migration + knee) | CN3 |
| T1 | E2 | proxy overhead per tool | feasibility |
| T2 | E8 | background throughput under saturation | fairness |

**Section ↔ contribution:** Intro+characterization (F1–F2) → cross-layer attribution headline (F3) → payload-semantic scheduling (F4) + contention migration (F7) → session-SLO model (F5–F6) → related work (§3, honest positioning) → discussion (limitations: single backend type, synthetic latencies, client header requirement, scoop-check is a snapshot).

**Discipline:** no single experimental outcome can sink the paper — if scheduling beats scale-out, CN1+CN2 win; if scale-out beats scheduling, the *attribution* and *migration* results (CN1+CN3) are the finding. The proxy is the instrument; the measurement is the paper. Hold the gates; keep the "appears open" hedge.

---

## 17. Verified source index

| Work | ID |
|---|---|
| Rutgers — Network & Systems Performance Characterization of MCP-Enabled LLM Agents | arXiv:2511.07426 |
| HiveMind — OS-Inspired Scheduling for Concurrent LLM Agent Workloads | arXiv:2604.17111 |
| Justitia — Fair & Efficient Scheduling of Task-parallel LLM Agents | arXiv:2510.17015 |
| PROSERVE — Unified Multi-Priority Request Scheduling for LLM Serving | arXiv:2512.12928 |
| Scheduling the Unschedulable — Black-Box LLM Inference at Scale | arXiv:2604.06970 |
| SLO-Aware Scheduling for LLM Inferences | arXiv:2504.14966 |
| FairBatching | arXiv:2510.14392 |
| DynamoLLM (HPCA 2025) | arXiv:2408.00741 |
| AgentSLA — Towards a Service Level Agreement for AI Agents | arXiv:2511.02885 |
| NetMCP — Network-Aware MCP Platform (SONAR) | arXiv:2510.13467 |
| Atomix — Timely, Transactional Tool Use for Reliable Agentic Workflows | arXiv:2602.14849 |
| CONCUR — Congestion-Based Concurrency Control for Agentic Batch Inference | arXiv:2601.22705 |
| QWin — Enforcing Tail Latency SLO at Shared Storage Backend | arXiv:2106.09206 |
| Semantic Scheduling for LLM Inference | arXiv:2506.12204 |
| A Tale of Two Scales — Horizontal vs Vertical Scaling for Inference Serving | arXiv:2407.14843 |
| Cortex/Asteria — Semantic cross-region caching for agentic tool access | arXiv:2509.17360 |
| From Agent Loops to Structured Graphs (scheduler-theoretic) | arXiv:2604.11378 |
| Astraea — State-Aware Scheduling Engine for LLM Agents | arXiv:2512.14142 |
| HexAGenT — Workflow- & Heterogeneity-Aware Agentic Serving | arXiv:2605.16637 |
| A Measurement Study of MCP Ecosystem | arXiv:2509.25292 |
| ReliabilityBench | arXiv:2601.06112 |
| ToolFusion (semantic caching + coalescing) | github.com/HetanshWaghela/ToolFusion |
| mcp-backpressure (FastMCP middleware) | github.com/nulone/mcp-backpressure |
| MCPProxy tool-annotation routing | mcpproxy.app (Mar 2026) |
| TM Dev Lab — Multi-Language MCP Server Performance Benchmark v1/v2 | tmdevlab.com |
| digitalapplied — 100 MCP Servers Stress-Tested + SLO Design Framework | digitalapplied.com |
| MCP 2026-07-28 stateless spec release candidate | blog.modelcontextprotocol.io |
| Commercial MCP gateways (Bifrost/Tyk/Kong/Cloudflare/MintMCP/TrueFoundry/Pomerium) | vendor docs |
| Parekh & Gallager — GPS/WFQ delay bounds | IEEE/ACM ToN, 1993 |
| Lusser's law (series reliability = Π p_i) | reliability engineering, 1950s |

---

*Status: post-PIVOT, post-scoop-check (June 2026). Single consolidated plan. Claims hedged; re-verify §16 before submission.*
