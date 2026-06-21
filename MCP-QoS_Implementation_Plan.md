# MCP-QoS — Full Detailed Implementation Plan (v2, post-PIVOT)

> **Supersedes** the original `Implementation.md` (which targets the now-falsified "first/zero-competition/novel-framework" framing).
> **Direction:** measurement-and-model paper. The proxy is an *instrument*, not the headline.
> **Anchored novelty (verified uncontested, see `MCP-QoS_Research_Assessment.md` Addendum R2):**
> - **N1** Cross-layer QoS attribution — *where should agent QoS live?*
> - **N2** Payload-semantic, effect- & backend-aware MCP scheduling (only possible because MCP calls are typed/effectful)
> - **N3** Contention migration under the 2026-07-28 stateless spec
> - **N4** Enforceable joint latency×success session SLO (modeling on Lusser's law)
> **Target:** workshop short paper (priority) → ICPE (primary) / Middleware (secondary).
> **Explicitly NOT claimed novel:** transparent QoS proxy, WFQ, token bucket, adaptive throttle, retry coordination, semantic caching, reliability compounding — all scooped (HiveMind 2604.17111, Justitia 2510.17015, PROSERVE 2512.12928, Cortex/Asteria 2509.17360, Lusser's law).

---

## Table of Contents
1. [Thesis & Framing](#1-thesis--framing)
2. [Research Questions, Hypotheses, Novelty Map](#2-research-questions-hypotheses-novelty-map)
3. [System Architecture (testbed = the instrument)](#3-system-architecture)
4. [Component Specifications](#4-component-specifications)
5. [Formal Models](#5-formal-models)
6. [Experiment Plan (RQ → experiment → figure)](#6-experiment-plan)
7. [Technology Stack & Rationale](#7-technology-stack--rationale)
8. [Repository Structure](#8-repository-structure)
9. [Phase-by-Phase Plan with Gates](#9-phase-by-phase-plan-with-gates)
10. [Statistical & Reproducibility Methodology](#10-statistical--reproducibility-methodology)
11. [Risk Register](#11-risk-register)
12. [Resource Requirements](#12-resource-requirements)
13. [Go / No-Go Decision Gates](#13-go--no-go-decision-gates)
14. [Paper Assembly & Figure Manifest](#14-paper-assembly--figure-manifest)

---

## 1. Thesis & Framing

**One-sentence thesis.** *The mechanism war for agent QoS is over (GPU: Justitia; LLM-API: HiveMind; routing: NetMCP); the open questions are where QoS should be enforced, what a scheduler can do only because MCP calls are typed and effectful, and where contention goes when MCP scales out statelessly — we answer all three with a controlled cross-layer testbed and a session-level SLO model.*

**What we build vs what we claim.**
- **Build:** an MCP-tool-layer QoS proxy (instrument), a payload-semantic classifier, a shared-backend contention model, and a cross-layer harness that also drives an API-layer comparator (HiveMind, MIT-licensed) and a scale-out comparator.
- **Claim:** (a) the first peer-reviewed multi-agent, mixed-tier MCP characterization with per-component decomposition; (b) the cross-layer attribution result; (c) the payload-semantic scheduling mechanism + its formal session SLO; (d) the contention-migration result.

**Honesty rails baked into the plan.**
- Every "first" is scoped to "first peer-reviewed."
- Every predicted number is labeled a hypothesis until measured.
- The headline experiment (N1) is designed to be **interesting even if QoS loses to scale-out**.
- HiveMind is used as an *honest comparator*, not hidden as a threat.

---

## 2. Research Questions, Hypotheses, Novelty Map

| RQ | Question | Hypothesis | Proves novelty | Risk if wrong |
|---|---|---|---|---|
| **RQ1** | How do P50/P95/P99 and success-rate degrade for a *shared* MCP server as N=1..100 mixed-tier agents scale, and which component dominates the tail? | Non-linear P99 with a cliff; at high N queue+backend dominate the tail | Characterization (first peer-reviewed, mixed-tier) | Curve is boring/linear → still publishable as negative result |
| **RQ2** | Given a fixed resource budget, does enforcing QoS at the **MCP-tool layer**, the **LLM-API layer** (HiveMind), or **scale-out** buy the most end-to-end *session-SLO* attainment? | Layer that helps depends on where the bottleneck sits; tool-layer wins when the shared backend is contended | **N1 (headline)** | "Scale-out always wins" → reframe as *when scheduling is unnecessary* (still a result) |
| **RQ3** | Can a scheduler that reads the **typed JSON-RPC payload** (cost class + effect class) beat an opaque scheduler (HiveMind-style) and FIFO on the same MCP workload? | Yes, by deferring/coalescing idempotent reads and protecting effectful writes + the shared backend | **N2** | Prediction inaccurate → fall back to historical-EWMA cost model; report accuracy |
| **RQ4** | Under the **stateless spec**, where does the bottleneck move as MCP instances scale over a fixed backend? | Contention migrates from MCP server → shared tool backend; scale-out has a knee | **N3** | No migration observed → bound the regime where it holds |
| **RQ5** | Does an **enforceable joint latency×success session SLO** (effect-aware retry) raise session attainment without inflating effectful-call latency? | Yes for read-heavy sessions; bounded gain for write-heavy | **N4** | Gain marginal → report honestly; model still a contribution |

**Novelty defense table (what each must cite & beat):**

| Novelty | Closest prior art | Our delta |
|---|---|---|
| N1 cross-layer attribution | HiveMind (API only), Justitia (GPU only) | first *comparison across layers* for end-to-end session SLO |
| N2 payload-semantic scheduling | ToolFusion/Cortex (caching), Speculative Tool Exec 2603.18897 (speculation), HiveMind (opaque) | payload semantics + effect class drive a *scheduler* that protects the shared backend |
| N3 contention migration | none (spec is weeks old) | first measurement of bottleneck relocation under stateless scale-out |
| N4 joint session SLO | AgentSLA (no composition), Lusser's law (success only) | enforceable joint latency×success SLO with effect-aware retry |

---

## 3. System Architecture

The testbed is the contribution. Five planes; everything is instrumented.

```
 ┌──────────────────────────── MEASUREMENT / TRACE PLANE ─────────────────────────────┐
 │  per-stage ns timestamps → trace store (Parquet) → analysis (pandas) → figures      │
 └─────────────────────────────────────────────────────────────────────────────────────┘
        ▲ taps        ▲ taps              ▲ taps                 ▲ taps          ▲ taps
        │             │                   │                      │              │
 ┌────────────┐  ┌──────────────┐  ┌───────────────────────────────────┐  ┌──────────┐  ┌───────────────┐
 │ LOAD GEN   │  │ API-LAYER    │  │        MCP-QoS PROXY (instrument)   │  │ MCP SVRS │  │ SHARED BACKEND│
 │ N agents,  │─▶│ COMPARATOR   │─▶│ 1 Payload-semantic classifier       │─▶│ stateless│─▶│ ONE Postgres  │
 │ tiers,     │  │ (HiveMind,   │  │   (tier + cost-class + effect-class) │  │ ≥3 impls │  │ + ONE rate-   │
 │ call-graphs│  │  MIT, opt.)  │  │ 2 Token bucket (Redis Lua)           │  │ Py/Go/Node│  │ limited API   │
 └────────────┘  └──────────────┘  │ 3 TRUE WFQ (virtual-time / WF2Q)     │  │ N replicas│  │  stub         │
                                    │ 4 Backend-aware admission (semaphore │  └──────────┘  └───────────────┘
                                    │   per shared backend, util target)   │      ▲ round-robin LB
                                    │ 5 SLO monitor (sliding p99 + success)│      │ (stateless spec: any req→any inst)
                                    │ 6 Adaptive throttle (hysteresis)     │
                                    │ 7 Effect-aware retry/coalesce        │
                                    └──────────────────────────────────────┘
   Cross-layer knobs (N1 full-factorial): {MCP-proxy on/off} × {API-comparator on/off} × {scale-out 1..K instances}
```

**Key architectural commitments (changed from the old plan):**
1. **Shared backend is a first-class node.** One Postgres and one rate-limited external-API stub sit behind *all* MCP instances. This is where N3's migrated contention lands and what N2's backend-aware admission protects. The old plan had no shared backend and could not express RQ4 at all.
2. **Stateless spec target (2026-07-28).** No `Mcp-Session-Id`. Classifier uses `X-Agent-Tier` header + a rate/pattern fallback. Proxy fronts a round-robin LB over N stateless instances.
3. **API-layer comparator is real, not strawman.** Use HiveMind (open-source MIT) unmodified as the API-layer scheduler for N1. Honest and strong.
4. **True WFQ, not DRR.** Virtual-time (WF2Q+) so Parekh–Gallager applies; no DRR/Parekh mismatch.

---

## 4. Component Specifications

### 4.1 Payload-Semantic Classifier (N2 — the MCP-only capability)
**Input:** raw JSON-RPC request (`method`, `params.name`, `params.arguments`) + `X-Agent-Tier` header.
**Output:** `(tier, cost_class, effect_class, backend_id, dedup_key)`.

- **Tier:** `INTERACTIVE | BATCH | BACKGROUND` from header; fallback = call-rate classifier (EWMA of calls/min → downgrade runaway sessions).
- **Effect class** (drives admission/retry/coalesce):
  | Class | Examples | Scheduler policy |
  |---|---|---|
  | `READ` (idempotent) | `read_file`, `search_docs`, `query_db SELECT` | deferrable, retry-safe, **coalescable** |
  | `WRITE` (effectful) | `write_db`, `send_email`, `create_pr` | protect latency, **never dedup**, retry only with idempotency key |
  | `EXTERNAL` (paid/rate-limited) | third-party API tool | cost-bearing, backend-rate-limit aware |
  | `STREAM` (long-lived) | streaming tool | separate lane, no HoL impact |
- **Cost class** = `f(static tool profile, argument features, historical EWMA[(tool, arg-signature)])`. Argument features e.g. SQL `LIMIT`/wildcard presence, declared file size, page count. Start with a 3-bucket classifier (`S/M/L`), refine with online EWMA correction. **Honest fallback:** if argument-based prediction accuracy < 70%, drop to pure historical EWMA per tool and report it.
- **backend_id:** which shared backend the tool hits (Postgres vs API stub) — enables backend-aware admission.
- **dedup_key:** hash of `(tool, normalized_args)` for single-flight coalescing of in-flight identical READs (cite ToolFusion/Cortex; our use is *scheduling-integrated*).

### 4.2 Token Bucket (per agent) — Redis Lua (known mechanism)
Per-tier `(capacity, refill)`; atomic Lua. **Not claimed novel.** Used as policing layer under WFQ.

### 4.3 TRUE WFQ Scheduler (virtual-time) — so the model is honest
- Implement **Start-time Fair Queuing (SFQ)** / **WF2Q+** with per-flow virtual start/finish times; dequeue minimum virtual finish time.
- Per-tier weights `w_π` derived **from SLO targets via the model (§5)**, not hand-picked.
- Redis sorted set keyed on virtual finish time; system virtual clock advances on dispatch.
- **Why:** Parekh–Gallager delay bounds apply to GPS/WFQ, not DRR. This removes the DRR/Parekh mismatch flagged in the assessment.

### 4.4 Backend-Aware Admission (N2/N3 — invisible to HiveMind)
- Per shared backend, a concurrency limiter (semaphore size `c_b`) sized to keep backend utilization below its measured knee (`ρ* ≈ 0.7`).
- When backend queue depth rises, admission throttles **the tier/cost-class hitting that backend**, not all traffic — so a slow Postgres doesn't penalize agents using the fast file tool.
- This is the mechanism that lets the proxy "protect the DB," which a homogeneous-endpoint proxy structurally cannot.

### 4.5 SLO Monitor (latency **and** success)
- Sliding 60 s window per `(tier, cost_class)`; `SortedList` for O(log n) insert / O(1) percentile.
- Tracks **p50/p95/p99 latency AND success rate AND session-success** (joint metric, §5.3).
- Emits `STRESS / VIOLATION / RECOVERY` events to the throttle.

### 4.6 Adaptive Throttle (hysteresis) — known mechanism
- On interactive VIOLATION: tighten lower-tier refill (×0.5 batch, ×0.2 background); restore only after p99<60% SLO for 30 s. **Not claimed novel;** included for completeness/baseline parity with HiveMind.

### 4.7 Effect-Aware Retry / Coalesce (N4 enabler)
- READ failures (timeout/5xx) → bounded retry with **global** budget (avoid retry-storm; cite HiveMind) + single-flight coalescing.
- WRITE failures → retry only if an idempotency key is present; else surface to agent.
- This is what lifts session-success `p` in N4 without inflating effectful-call latency.

### 4.8 Latency Decomposer (RQ1)
Per request, separate: `serialize | classify+schedule (proxy overhead) | queue wait | network RTT | backend exec | parse`. Network RTT via periodic heartbeat; backend exec = server-reported − RTT. Exported with labels → Figure 2 stacked bars.

### 4.9 Load Generator (sessions, tiers, call-graphs)
- Agents emit **sessions** = ordered tool-call sequences (call k+1 may depend on call k's result → models the real dependency, but we do NOT claim DAG-scheduling novelty; cite From-Agent-Loops 2604.11378).
- Profiles: INTERACTIVE (10 calls, bursty, read-heavy), BATCH (200 calls, db-heavy), BACKGROUND (1000 calls, external-API-heavy).
- Arrival: Poisson + bursty; concurrency N ∈ {1,5,10,15,20,25,30,40,50,75,100}.
- Built on asyncio+httpx; if Python can't sustain 100 agents cleanly, switch the generator to `k6` or Go (gate in Phase 1).

### 4.10 Reference MCP Servers (≥3 implementations, stateless)
- FastMCP/Python, Node MCP SDK, Go MCP server — all targeting 2026-07-28 statelessness, all pointing at the **shared** Postgres + API stub.
- Tools: `file_read (~5ms)`, `db_query_simple (~30ms)`, `db_query_complex (~150ms)`, `slow_api (~500ms)`, `write_record (effectful)`.

---

## 5. Formal Models

### 5.1 Per-call SLO (per tier π, cost class c)
`SLO_call(π,c) = P[ L ≤ τ_{π} | tier=π, cost=c ] ≥ α_π`, with `τ_interactive=150ms, α=0.99; τ_batch=500ms, α=0.95`.

### 5.2 WFQ delay bound (Parekh–Gallager, true WFQ only)
For backlogged tier π under leaky-bucket `(σ_π, ρ_π)` arrivals and total rate R:
`D_π ≤ σ_π / r_π + (L_max / r_π) + (L_max / R)`, where `r_π = R · w_π / Σ w_j`.
Weights chosen so the bound meets `τ_π`. **Validated empirically in Exp-6 with a reported error term** (target <15%, acceptable <30% with correction factor).

### 5.3 Joint latency×success **session** SLO (N4 — the novel sliver)
A session `s` of `k` calls succeeds iff *every* call succeeds **and** total latency ≤ budget:
```
P_success(s)      = Π_{i=1..k} p_i                      # Lusser's law (KNOWN — not claimed novel)
P_latency(s)      = P[ Σ_{i=1..k} L_i ≤ B_s ]
SLO_session(π)    = P[ session meets BOTH ] ≥ β_π        # JOINT — the contribution
```
Effect-aware retry raises `p_i` for READ calls (retry lifts success) while bounding added latency to those calls only; WRITE `p_i` unchanged (no unsafe retry). The model predicts the *attainable* `β_π` as a function of read-fraction and retry budget — this is what no prior work composes.

### 5.4 Backend contention model (N3)
Model each shared backend as M/G/1 (or M/M/c) with service rate μ_b and offered load from all MCP instances. As instances K↑ over fixed μ_b, end-to-end p99 is bounded below by backend queueing once `Σλ → μ_b·ρ*`. Predicts the **knee** where scale-out stops helping and the bottleneck has migrated — measured in Exp-7.

---

## 6. Experiment Plan

| Exp | RQ / Novelty | Setup | Metrics | Success criterion | Figure |
|---|---|---|---|---|---|
| **E1 Baseline characterization** | RQ1 | direct agent→server, N=1..100, ≥3 impls, no proxy | p50/p95/p99, success, queue depth, errors | reproduce TM Dev Lab/digitalapplied ranges, then extend to mixed-tier | F1 degradation curves; F2 decomposition @N=50 |
| **E2 Proxy overhead** | gate | single agent, bucket full, queue empty | (with−without proxy) per tool | p99 overhead < 5 ms (HiveMind shows it's feasible) | T1 |
| **E3 Cross-layer attribution** | **RQ2 / N1** | full factorial: {MCP-proxy}×{HiveMind API-comparator}×{scale-out K} under fixed total budget | end-to-end **session-SLO attainment** | identify which layer wins in which regime; result holds even if scale-out wins | **F3 (headline)** heatmap layer×regime |
| **E4 Payload-semantic vs opaque** | **RQ3 / N2** | same MCP load: FIFO vs opaque-QoS (HiveMind-style) vs payload-semantic proxy | session-SLO, backend util, effectful-call p99, $ cost | payload-semantic ≥ opaque on session-SLO **and** lower backend overload | F4 |
| **E5 Joint session SLO** | **RQ5 / N4** | read-heavy vs write-heavy sessions, effect-aware retry on/off | P_success, P_latency, joint attainment | joint attainment ↑ for read-heavy without effectful p99 inflation | F5 |
| **E6 Model validation** | model | predict p99 (5.2) & joint β (5.3) vs measured | predicted−measured | within 15% (or <30% + correction) | F6 scatter |
| **E7 Contention migration** | **RQ4 / N3** | scale stateless instances K=1..8 over fixed Postgres | bottleneck location (proxy/server/backend), knee | demonstrate migration + locate knee | F7 |
| **E8 Starvation-freedom** | fairness | 50 int + 50 batch saturating; inject 10 background | background throughput | ≥ θ_min=0.5 calls/s always | T2 |

**Each experiment: 3–5 repetitions, randomized order, fixed seeds, reported with 95% CIs.**

---

## 7. Technology Stack & Rationale

| Concern | Choice | Rationale / change from old plan |
|---|---|---|
| Proxy | **Python 3.13 + FastAPI**, with a **Go fallback gate** | Python first for speed of dev; if E2 overhead fails, port hot path to Go (TM Dev Lab shows Python ceiling). Decision in Phase 2. |
| Scheduler | **true WFQ (WF2Q+)** | fixes DRR/Parekh mismatch |
| State | Redis (Lua bucket, sorted-set WFQ) | atomic, fast |
| Percentiles | `sortedcontainers.SortedList` | O(log n)/O(1) |
| Shared backend | **PostgreSQL + rate-limited API stub** | NEW — required for N2/N3; real contended resource |
| API-layer comparator | **HiveMind (MIT)** | honest, strong N1 comparator |
| MCP servers | FastMCP (Py), Node SDK, Go | ≥3 impls, stateless spec |
| Load gen | asyncio+httpx → **k6/Go fallback** | avoid generator being the bottleneck |
| Metrics | Prometheus + Grafana | standard |
| Traces | Parquet + pandas | analysis/figures |
| Repro | Docker Compose (one-command stack) | artifact badge |
| Stats | scipy (Mann–Whitney U, bootstrap CIs) | significance |

No GPU required for N1 as scoped (LLM inference modeled as parameterized delay/cost; real GPU-layer comparison = future work, stated explicitly).

---

## 8. Repository Structure

```
mcp-qos/
├── proxy/
│   ├── main.py                  # FastAPI entrypoint (stateless-spec aware)
│   ├── classifier.py            # N2: tier + cost-class + effect-class + backend_id + dedup_key
│   ├── cost_model.py            # argument-feature + EWMA cost predictor (+accuracy logging)
│   ├── token_bucket.py          # Redis Lua
│   ├── wfq.py                   # TRUE virtual-time WFQ (WF2Q+)
│   ├── backend_admission.py     # N2/N3: per-backend semaphore + util-target throttle
│   ├── slo_monitor.py           # latency + success + session-success sliding windows
│   ├── adaptive_throttle.py     # hysteresis
│   ├── retry_coalesce.py        # N4: effect-aware retry + single-flight
│   ├── decomposer.py            # per-stage ns timing
│   └── forwarder.py             # httpx → round-robin LB over stateless instances
├── comparators/
│   └── hivemind/                # vendored MIT HiveMind for API-layer arm of E3
├── backends/
│   ├── postgres/                # schema + seed (the shared contended DB)
│   └── api_stub/                # rate-limited external-API stub
├── mcp_servers/
│   ├── fastmcp_py/  node_sdk/  go_server/   # ≥3 stateless impls, shared backend
├── load_generator/
│   ├── sessions.py              # call-graph session model
│   ├── profiles.py              # interactive/batch/background
│   └── runner.py                # asyncio/k6 driver, configurable N
├── analysis/
│   ├── plot_degradation.py  plot_decomposition.py
│   ├── plot_crosslayer.py   plot_payload_vs_opaque.py
│   ├── plot_session_slo.py  plot_model_validation.py  plot_migration.py
│   └── stats.py                 # Mann–Whitney U, bootstrap CIs
├── experiments/                 # e1..e8 scripts, pinned configs, seeds
├── docker-compose.yml           # proxy + comparator + 3 servers + redis + postgres + api_stub + prom + grafana
├── paper/figures/               # auto-generated
└── README.md                    # one-command reproduce
```

---

## 9. Phase-by-Phase Plan with Gates

> Calendar assumes ~part-time; full-time ≈ 0.6×. Each phase ends in a **hard gate** that can trigger a pivot.

### Phase 0 — Setup & Spec Alignment (Weeks 1–2)
- **Tasks:** read 2026-07-28 spec RC; stand up Docker Compose skeleton (redis, postgres, api_stub, one FastMCP server); vendor HiveMind; confirm stateless request flow (any req → any instance) works through a round-robin LB.
- **Deliverable:** empty stack boots with `docker compose up`; a single tool call traverses proxy→LB→server→Postgres and returns.
- **Gate G0:** stateless round-trip works end-to-end. **Risk:** spec ambiguity → fall back to 2025-11-25 with an explicit migration section.

### Phase 1 — Testbed + Honest Baseline (Weeks 2–5)
- **Tasks:** implement decomposer + load generator + 3 server impls + shared backend seed; run **E1** and **E2-precursor**.
- **Deliverable:** F1 degradation curves, F2 decomposition; a table reproducing published industry ranges (TM Dev Lab/digitalapplied) before extending to mixed-tier.
- **Gate G1 (credibility):** *reproduce a known industry result* within tolerance. If we can't, the measurement method is wrong — stop and fix before any novelty claim.

### Phase 2 — MCP Proxy Core + Payload-Semantic Classifier (Weeks 5–9)
- **Tasks:** classifier (tier/cost/effect/backend/dedup), token bucket, decomposer integration, forwarder; **measure proxy overhead (E2)**; log cost-prediction accuracy.
- **Deliverable:** working transparent proxy; T1 overhead table; cost-model accuracy report.
- **Gate G2 (performance):** p99 proxy overhead **< 5 ms** on the target impl. **If Python fails → port hot path to Go now** (don't defer).

### Phase 3 — True WFQ + Backend-Aware Admission + Formal Model (Weeks 9–13)
- **Tasks:** WF2Q+ scheduler; per-backend admission semaphore; effect-aware retry/coalesce; write §5 models; derive weights from SLO targets.
- **Deliverable:** scheduler with verified weight ratios (E8 starvation); §5 model document; backend-util controller.
- **Gate G3 (model honesty):** measured WFQ weight ratios match design; Parekh–Gallager bound is non-vacuous on a smoke test.

### Phase 4 — Cross-Layer Harness + The Hard Experiments (Weeks 13–19)
- **Tasks:** wire the full-factorial harness (MCP-proxy × HiveMind × scale-out); run **E3 (N1 headline)**, **E4 (N2)**, **E5 (N4)**, **E7 (N3)**.
- **Deliverable:** F3 (cross-layer heatmap), F4, F5, F7 + raw traces.
- **Gate G4 (the science gate):** the cross-layer result is **interesting in every branch** — including "scale-out dominates" (→ reframe as *when scheduling is unnecessary and why*). No single outcome kills the paper.

### Phase 5 — Model Validation, Write-up, Artifact (Weeks 19–28)
- **Tasks:** E6 model validation; generate all figures from scripts; Mann–Whitney + bootstrap CIs; write paper with honest positioning vs HiveMind/Justitia/PROSERVE/Scheduling-the-Unschedulable/AgentSLA/TM Dev Lab; package artifact.
- **Deliverable:** complete draft + public reproducible repo; submit workshop short paper (priority), then ICPE/Middleware.
- **Gate G5 (submission):** every statistic has a live citation; every "first" is scoped to "first peer-reviewed"; artifact reproduces F1–F7 from `docker compose up`.

**Mermaid timeline:**
```mermaid
gantt
    title MCP-QoS Implementation (28 weeks, part-time)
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

## 10. Statistical & Reproducibility Methodology
- **Repetitions:** 3–5 per condition; randomized order; fixed seeds recorded.
- **Significance:** Mann–Whitney U on per-minute compliance across runs (non-normal); **bootstrap 95% CIs** on all reported percentiles (percentiles are not t-test friendly).
- **Effect size:** report Cliff's delta alongside p-values (avoid p-hacking on large N).
- **Sensitivity:** vary tool-latency profiles, read/write mix, weights — show qualitative invariance.
- **Reproducibility:** pinned dependency lockfiles, seeded workloads, `docker compose up` reproduces every figure; traces released as Parquet; aim for ACM artifact "Reproduced" badge.

---

## 11. Risk Register

| # | Risk | L | Impact | Mitigation |
|---|---|---|---|---|
| R1 | **Someone extends HiveMind to MCP first** | Med | High | Lead with N1 cross-layer + N3 migration (measurement, hard to scoop); submit workshop short paper early for priority |
| R2 | Python proxy overhead > 5 ms at N=100 | Med | High | G2 gate → port hot path to Go/Rust; HiveMind proves <3ms is achievable |
| R3 | Cost-from-arguments prediction inaccurate | Med | Med | Fall back to per-tool historical EWMA; report accuracy honestly; N2 still holds via effect-class + backend-awareness |
| R4 | QoS shows no benefit vs scale-out (E3) | Med | Med→High | **Designed-in**: reframe as "when scheduling is unnecessary"; the *attribution* is the contribution either way |
| R5 | Parekh–Gallager bound too loose under bursty load | Low-Med | Med | Report empirical correction factor; <30% error + correction is publishable |
| R6 | No contention migration observed (E7) | Low | Med | Bound the regime; negative result still informs the stateless-spec community |
| R7 | Stateless spec changes again before submission | Low | Med | Scope to a named spec date; keep classifier header-based and spec-version-agnostic |
| R8 | Synthetic workloads unconvincing | Med | Med | Parameterize from digitalapplied/TM Dev Lab distributions; ≥3 server impls; sensitivity study |
| R9 | Single shared-backend too simple | Low | Med | Test Postgres + rate-limited API stub (two backend types); discuss multi-backend as future work |

---

## 12. Resource Requirements
- **Machines:** the cross-layer testbed wants component isolation — 3 VMs (8 vCPU / 16–32 GB) is comfortable: (a) load gen + comparator, (b) proxy + servers, (c) Postgres + api_stub + Redis + Prometheus. A single 16 GB laptop works for E1/E2/E4/E5 but **not** for clean N1 isolation.
- **Cloud cost:** ~$300–1,500 in credits over 6 months.
- **No GPU** (LLM inference modeled as parameterized delay/cost; real GPU-layer arm = future work, stated).
- **Software:** all open-source (FastAPI, Redis, Postgres, FastMCP, Node/Go MCP SDKs, HiveMind, Prometheus/Grafana, k6, scipy/pandas, Docker).

---

## 13. Go / No-Go Decision Gates
| Gate | Question | No-Go action |
|---|---|---|
| G0 | Stateless round-trip works? | Fall back to 2025-11-25 spec + migration section |
| G1 | Can we reproduce a known industry MCP result? | Stop; fix measurement method before any novelty claim |
| G2 | Proxy overhead < 5 ms? | Port hot path to Go; if still fails, scope to lower N |
| G3 | WFQ weights + bound behave? | Drop Parekh–Gallager, use DRR's own bounds; reduce model claim |
| G4 | Is the cross-layer result interesting in all branches? | (Designed yes) — reframe to "when QoS is unnecessary" |
| G5 | Every stat cited, every "first" scoped, artifact reproduces? | Delay submission one cycle; do not ship overclaims |

---

## 14. Paper Assembly & Figure Manifest

| Figure/Table | From | Shows | Carries novelty |
|---|---|---|---|
| F1 | E1 | p50/p95/p99 + success vs N, per impl | Characterization |
| F2 | E1 | latency decomposition @N=50 | Characterization |
| **F3** | **E3** | **cross-layer SLO attainment heatmap (layer × regime)** | **N1 (headline)** |
| F4 | E4 | payload-semantic vs opaque vs FIFO | N2 |
| F5 | E5 | joint session-SLO, effect-aware retry on/off | N4 |
| F6 | E6 | predicted vs measured (p99 + β) | model validity |
| F7 | E7 | bottleneck location vs instances K (migration + knee) | N3 |
| T1 | E2 | proxy overhead per tool | feasibility |
| T2 | E8 | background throughput under saturation | fairness |

**Section ↔ contribution map:** §3 Characterization (F1–F2) → §4 Session-SLO model (§5.3) → §5 Cross-layer attribution (F3) → §6 Payload-semantic scheduling (F4) + contention migration (F7) → §7 Model validation (F6) → §8 Related work (HiveMind/Justitia/PROSERVE/Scheduling-the-Unschedulable/AgentSLA/NetMCP/TM Dev Lab, honest positioning).

---

### Closing note on discipline
This plan is built so that **no single experimental outcome can sink it**: if scheduling beats scale-out, N1+N2 win; if scale-out beats scheduling, the *attribution* and *migration* results (N1+N3) are the finding. The proxy is the instrument; the measurement is the paper. Build in this order, hold the gates, and do not relax the "first peer-reviewed" scoping.
