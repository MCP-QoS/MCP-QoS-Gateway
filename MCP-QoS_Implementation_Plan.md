# MCP-QoS — Advanced MSc Thesis Plan (Consolidated, Single Source of Truth)

> **Level:** German MSc thesis (TUM/RWTH/KIT/Saarland/TU-Darmstadt grade) — ~6 months full-time core + stretch.
> **Type:** systems thesis with formal modeling, control, learning, and a calibrated simulator. Near-publishable (ICPE/Middleware).
> **Thesis frame:** *A formally-grounded, learning-augmented, closed-loop **cross-layer QoS placement controller** for Model Context Protocol agent tool serving, evaluated on a distributed testbed and a calibrated discrete-event simulator.*
> **Working title:** *Where Should Agent QoS Live? A Cross-Layer QoS Placement Controller for Model Context Protocol Tool Serving under Multi-Agent Load.* (The proxy artifact is named **MCP-QoS**; the system is **not** the title — see §2.)

> ### EPISTEMIC STATUS — read first
> Depth ≠ novelty. This plan adds **technical and methodological depth** (theory, control, learning, simulation, distributed engineering) on top of an honest research spine. It does **not** re-inflate novelty claims. "Did not find a scooping paper" ≠ "none exists" — a later search already caught one we missed (Rutgers arXiv:2511.07426). Every "appears open" is conditional; **re-run the scoop-check (§16) before submission.** Do not claim to have invented queueing theory, MPC, WFQ, or transparent proxies — those are the *substrate*; the contributions are the cross-layer placement problem and its MCP-specific instantiation.

---

## Table of Contents
1. [From measurement study to advanced thesis](#1-from-study-to-thesis)
2. [Contributions — depth vs novelty (graded, hedged)](#2-contributions)
3. [Honest novelty position & competitive landscape](#3-novelty-and-landscape)
4. [Research questions](#4-research-questions)
5. [System architecture (control plane + data plane + simulator)](#5-architecture)
6. [Component specifications](#6-components)
7. [Formal models (queueing network, placement optimization, MPC, SLO)](#7-formal-models)
8. [Experiment plan](#8-experiments)
9. [Technology stack](#9-stack)
10. [Repository structure](#10-repo)
11. [Phases — critical path + stretch, with gates](#11-phases)
12. [Statistics & reproducibility](#12-statistics)
13. [Risk register](#13-risks)
14. [Resources](#14-resources)
15. [Go / No-Go gates](#15-gonogo)
16. [Thesis structure, scoop-check & figure manifest](#16-thesis)
17. [Verified source index](#17-sources)

---

## 1. From study to thesis

The honest research spine (verified): **CN1** cross-layer QoS attribution (*where should agent QoS live?* — appears open ~70–80%), **CN2** payload-semantic/effect/backend-aware MCP scheduling (★★★, hedged), **CN3** contention migration under the stateless spec (open in MCP). The biggest leap from "measurement paper" to "advanced thesis" is to turn CN1 from a *question you measure* into a *problem you solve*: an online controller that decides **where to enforce QoS and how much to scale**, grounded in a formal model, made robust by learning, and evaluated at scale via simulation.

The four chosen depth axes compose into one coherent system:

```
THEORY (axis 2)  → a queueing-network model of the agent stack predicts the bottleneck + the placement/scale trade-off
      ↓ parameters
CONTROL (axis 1) → a QoS Placement Controller (QPC) acts on the model + live telemetry (closed loop)
      ↑ estimates
LEARNING (axis 3)→ online estimation + MPC handle parameter drift and distribution shift
SCALE (axis 4)   → a calibrated discrete-event simulator + k8s testbed give reach (1000s of agents, federation) and validation
```

This is genuinely thesis-grade and not scooped, **because the cross-layer placement problem (CN1) is the thing nobody has modeled** — the controller/theory/learning/sim are depth built on top of it.

---

## 2. Contributions

Graded honestly. "Novelty" = appears open in the literature reviewed; "Depth" = rigorous engineering/theory expected at MSc level but not claimed novel.

| ID | Contribution | Kind | Strength (thesis) | Novelty (hedged) |
|---|---|---|---|---|
| **C-A** | **QoS Placement Controller (QPC)** — closed-loop system that decides QoS-enforcement layer (MCP vs API) + scale-out level + scheduler config to maximize session-SLO attainment under a budget | System (axis 1) | ★★★★★ | the *problem* (CN1) appears open ~70–80%; the controller is the system contribution |
| **C-B** | **Queueing-network model of the agent tool-serving stack** + analytical placement/scale guideline + the contention-migration knee | Theory (axis 2) | ★★★★☆ | model is *depth*; the migration result (CN3) is the open bit |
| **C-C** | **Payload-semantic, effect- & backend-aware MCP scheduler** (the MCP-layer policy QPC can deploy) | Mechanism (CN2) | ★★★☆☆ | hedged ~60–70%; must be positioned vs Atomix/MCPProxy/CONCUR/QWin |
| **C-D** | **Online estimation + MPC under distribution shift** — learns per-tool cost/effect + arrival params, drives QPC robustly | Learning/control (axis 3) | ★★★★☆ | *depth*; novelty is the cross-layer placement state, not MPC itself |
| **C-E** | **Distributed testbed + calibrated discrete-event simulator** — k8s multi-node rig + DES validated to within a target error, used for scale/federation/isolation sweeps | Eval infrastructure (axis 4) | ★★★★☆ | *depth + reproducibility*; methodologically strong, an artifact in itself |
| CN5 | Per-component latency decomposition (serialize/queue/backend-exec/parse) | Method/figure | ★★☆☆☆ | open academically; input to C-B/C-D |
| CN4 | Dynamic session-context tiering | Enabler | ★★☆☆☆ | open; an input feature to the learner |

**Plain statement for the defense:** *The thesis poses and solves the cross-layer QoS-placement problem for MCP tool serving. The placement problem (C-A/CN1) and the MCP contention-migration result (C-B/CN3) appear open in the literature reviewed; the MCP-specific scheduler (C-C/CN2) is a hedged, carefully-positioned mechanism; the queueing model, MPC, simulator, and distributed testbed (C-B/C-D/C-E) are rigorous depth, not claimed-novel methods.*

---

## 3. Novelty and landscape

### 3.1 What is NOT claimed (verified scooped/known — do not reclaim)
Rutgers 2511.07426 (academic MCP perf characterization) kills "first characterization" incl. the "first peer-reviewed" rescue. HiveMind 2604.17111 (transparent QoS proxy, API layer) + commercial gateways kill "novel proxy." Justitia 2510.17015 kills WFQ+Parekh–Gallager-at-tool-layer. AgentSLA 2511.02885 kills "formal agent SLO." MCP tool annotations (spec 2025-03-26) + MCPProxy make "read effect class" standard. Atomix 2602.14849 (correctness) and CONCUR 2601.22705 (KV cache) and QWin 2106.09206 (storage backend) cover "effect-aware / shared-backend protection." Cortex/Asteria 2509.17360 + ToolFusion cover semantic coalescing. From-Agent-Loops 2604.11378 / Astraea 2512.14142 / HexAGenT 2605.16637 cover agent DAG scheduling. Lusser's law covers reliability compounding. Token bucket/priority/adaptive throttle/three-tier model are textbook.

### 3.2 Competitive landscape (verified; IDs in §17)

| Work | Layer | Covers | Gap it leaves |
|---|---|---|---|
| Rutgers 2511.07426 | MCP host | perf characterization (single-agent overhead) | no multi-agent contention, no cross-layer, no controller |
| HiveMind 2604.17111 | LLM-API gateway | transparent QoS proxy <3ms | no MCP, no model, opaque requests, single-layer |
| Justitia 2510.17015 | GPU/vLLM | WFQ + bounded delay | GPU layer only |
| PROSERVE 2512.12928 | LLM serving | multi-priority SLO | static priority, single-layer, token level |
| Scheduling-the-Unschedulable 2604.06970 | black-box LLM API | DRR + ordering + overload | LLM prompts, single-layer |
| AgentSLA 2511.02885 | spec/DSL | SLO model | no enforcement, no placement |
| NetMCP 2510.13467 | MCP routing | semantic+network routing | routing between servers, not in-server QoS/placement |
| Atomix 2602.14849 | tool runtime | transactional correctness | not QoS, not placement |
| CONCUR 2601.22705 | agentic inference | congestion control (KV cache) | not external backend, not cross-layer |
| QWin 2106.09206 | storage | shared-backend tail SLO | pre-agents, no effect semantics, single-layer |
| A Tale of Two Scales 2407.14843 | LLM inference | horizontal vs vertical scaling | within inference; not cross-layer agent stack |
| Niyama/QoServe, PolyServe, SLOs-Serve, SCORPIO | LLM inference | multi-SLO serving | within inference; no cross-layer attribution/placement |

**The open spine:** no reviewed work *models the agent tool-serving stack across layers and decides where to place QoS*. That is C-A/C-B (CN1/CN3).

---

## 4. Research questions

| RQ | Question | Contribution | If wrong |
|---|---|---|---|
| **RQ1** | How do P50/P95/P99 + success degrade for a shared MCP server as N=1..100 mixed-tier agents scale, and which component dominates the tail? | CN5 | linear → still a baseline result |
| **RQ2** | Can a **queueing-network model** of the agent stack predict end-to-end session-SLO and the bottleneck location within a bounded error? | C-B | high error → report + empirical correction; model still frames the controller |
| **RQ3** | **Where should QoS be enforced** (MCP layer vs API layer vs scale-out), and can a **controller** choose this online better than any static placement? | **C-A / CN1** | static wins → reframe as *when placement is trivial*; attribution still holds |
| **RQ4** | Does **payload-semantic, effect- & backend-aware** scheduling beat opaque scheduling + FIFO on MCP workloads, and protect the shared backend? | C-C / CN2 | weak → fall back to EWMA; report |
| **RQ5** | Under the **stateless spec**, where does contention migrate as instances scale over a fixed backend, and does the model predict the knee? | C-B / CN3 | no migration → bound the regime |
| **RQ6** | Does **online learning + MPC** keep SLO attainment under **distribution shift** (workload/tool-mix changes) where a static controller fails? | C-D | marginal → report; static controller still a contribution |
| **RQ7** | Does the **calibrated simulator** match the testbed within target error, and what do **large-scale / multi-backend / multi-tenant** sweeps reveal that the physical rig cannot? | C-E | sim-to-real gap large → use sim only for trends, not absolute claims |

---

## 5. Architecture

Three layers: a **data plane** (the request path), a **control plane** (the brain), and a **simulator** (the twin).

```
 ┌──────────────────────────────── CONTROL PLANE (the brain) ───────────────────────────────┐
 │  Telemetry  →  Online Estimator (per-tool cost/effect, arrival params)  →  Queueing Model  │
 │                                   │                                            │           │
 │                                   ▼                                            ▼           │
 │                         QoS PLACEMENT CONTROLLER (QPC) — MPC over a budget:                │
 │                         decisions = {enforce@MCP?, enforce@API?, scale-out K,              │
 │                                      WFQ weights w_π, backend admission c_b}               │
 └───────────────────────────────────────────┬───────────────────────────────────────────────┘
                                              │ applies config (closed loop)
 ┌──────────── MEASUREMENT/TRACE PLANE ───────┼─────────────────────────────────────────────┐
 │ per-stage ns timing → Parquet → analysis   │                                              │
 └────────────────────────────────────────────┼─────────────────────────────────────────────┘
        ▲ taps                                 ▼
 ┌────────────┐  ┌──────────────┐  ┌───────────────────────────────────┐  ┌──────────┐  ┌───────────────┐
 │ LOAD GEN   │  │ API-LAYER    │  │   MCP-QoS PROXY (data-plane policy) │  │ MCP SVRS │  │ SHARED BACKEND│
 │ N agents,  │─▶│ COMPARATOR   │─▶│ classifier(tier,cost,effect,backend)│─▶│ stateless│─▶│ Postgres +    │
 │ sessions,  │  │ (HiveMind,   │  │ token bucket · TRUE WFQ(WF2Q+)      │  │ ≥3 impls │  │ rate-limited  │
 │ shift gen  │  │  MIT)        │  │ backend-aware admission · monitor   │  │ K replicas│  │ API stub      │
 └────────────┘  └──────────────┘  │ effect-aware retry/coalesce         │  └──────────┘  └───────────────┘
                                    └───────────────────────────────────┘     ▲ round-robin LB (stateless)

 ┌──────────────── DISCRETE-EVENT SIMULATOR (calibrated digital twin) ───────────────┐
 │ same topology in SimPy; calibrated to testbed within target error; sweeps 1000s of │
 │ agents, multi-backend federation, cross-tenant isolation — regimes the rig can't.  │
 └────────────────────────────────────────────────────────────────────────────────────┘
```

**Why this is coherent:** the **model** (C-B) parameterized by the **estimator** (C-D) lets the **controller** (C-A) make placement decisions; the **data-plane scheduler** (C-C) is one of the controller's actuators; the **simulator** (C-E) validates and extends. The k8s deployment makes scale-out a real actuator (spin up/down MCP replicas).

---

## 6. Components

### Data plane (the request path)
- **6.1 Payload-semantic classifier (C-C/CN2/CN4):** from JSON-RPC → `(tier, cost_class, effect_class, backend_id, dedup_key)`. Effect class from MCP tool annotations where present, else inferred; cost class from argument features + per-`(tool,arg-sig)` EWMA (fallback to pure EWMA if argument accuracy <70%, reported). Tier from `X-Agent-Tier` + call-rate fallback (CN4).
- **6.2 Token bucket (Redis Lua):** per-tier policing. Known mechanism.
- **6.3 TRUE WFQ (WF2Q+):** virtual start/finish times; weights `w_π` **set by the controller**, not hand-picked.
- **6.4 Backend-aware admission (CN2/CN3):** per-backend semaphore `c_b` (controller-set) keeping utilization < knee `ρ*`; throttles only the class hitting the hot backend.
- **6.5 SLO monitor:** sliding p50/p95/p99 + success + session-success per `(tier,cost)`; emits events + telemetry to the control plane.
- **6.6 Effect-aware retry/coalesce:** global retry budget for READs (anti retry-storm; cite HiveMind) + single-flight; WRITEs retry only with idempotency key.
- **6.7 Latency decomposer (CN5):** per-stage ns timing → F-decomp.
- **6.8 Forwarder + stateless LB:** httpx → round-robin over K stateless MCP instances (2026-07-28 spec).

### Control plane (the brain)
- **6.9 Online estimator (C-D):** maintains live estimates of per-tool service-time distributions, effect/cost classes, per-tier arrival processes (rate + burstiness), and backend service rate μ_b. Methods: EWMA + change-point detection for drift; Bayesian/MLE for service-time params. Feeds C-B.
- **6.10 Queueing-network model (C-B):** open queueing network (see §7) computing predicted session-SLO and bottleneck location as a function of placement decisions. Fast to evaluate (closed-form / fixed-point) so the controller can query it per control interval.
- **6.11 QoS Placement Controller / QPC (C-A):** the core. Every control interval (e.g., 5–10s) it solves a budgeted optimization (§7.3): choose `{enforce@MCP, enforce@API, K, w_π, c_b}` to maximize predicted session-SLO attainment subject to a resource budget. Implemented as a **receding-horizon steady-state optimizer** (evaluates candidate placements against the current estimator snapshot; hysteresis + dwell prevent oscillation) with a **safe fallback** (static config) if the optimizer is infeasible/slow. Actuates: sets WFQ weights + admission limits (instant), toggles API-layer comparator, and scales MCP replicas via k8s (slow actuator → modeled with delay).
- **6.12 Learning/adaptation layer (C-D):** wraps QPC to handle distribution shift — detects regime change (estimator change-points), re-tunes the model, and (stretch) a contextual-bandit/RL policy that learns placement directly when the model is uncertain. Default = MPC on the estimated model; bandit/RL = stretch comparison.

### Simulator (the twin)
- **6.13 Discrete-event simulator (C-E):** SimPy model of the exact topology (load gen → optional API scheduler → MCP proxy/scheduler → K instances → shared backend). Driven by the same workload profiles. **Calibration protocol:** fit sim params to testbed E1/E4 runs; validate predicted p99/session-SLO within a target error (e.g., ≤20%) on held-out configs (E-sim). Then sweep: 1000s of agents, multiple backends (federation), cross-tenant isolation policies — regimes the physical rig can't reach.

### Deployment
- **6.14 k8s testbed:** multi-node; MCP servers as a Deployment (HPA disabled — QPC controls replica count via the API); proxy, comparator, Redis, Postgres, api_stub, Prometheus, Grafana as services. Network emulation (tc/Chaos Mesh) for latency/loss.

---

## 7. Formal models

**7.1 Per-call & session SLO.** `P[L ≤ τ_π | tier=π,cost=c] ≥ α_π`; session succeeds iff all calls succeed AND `Σ L_i ≤ B_s` → `SLO_session(π)=P[both]≥β_π`. `P_success(s)=Π p_i` (Lusser — KNOWN, model only).

**7.2 Queueing-network model (C-B).** Model the stack as an **open queueing network**: arrivals (per tier, Poisson+burst) → optional API-layer queue → MCP proxy queue (WFQ, K servers via the stateless LB) → **shared backend** as M/G/1 (Postgres) and a rate-limited token-bucket server (API stub). Use fixed-point / decomposition (e.g., QNA-style) to get per-node waiting times and end-to-end session latency distribution; compose with success probabilities. Output: predicted `β_π` and the **bottleneck node** as a function of K and placement. The **contention-migration knee** (CN3) = the K at which the dominant waiting term switches from MCP-proxy/server to the shared backend (`Σλ → μ_b·ρ*`). Validated in E2/E7.

**7.3 Placement optimization (C-A).** Decision vector `x = (e_MCP∈{0,1}, e_API∈{0,1}, K∈ℤ⁺, w_π∈Δ, c_b∈ℤ⁺)`. Objective: `max  Σ_π v_π · β_π(x)` (weighted session-SLO attainment, `v_π` tier values) subject to `cost(x) ≤ Budget` where `cost` counts instances + enforcement overhead. Solve per interval. Practical form: small mixed-integer program (OR-Tools/Gurobi) or a guided heuristic over the discrete K and binary flags with convex inner weight allocation. **Receding-horizon**: evaluate candidate placements against current estimates; apply the best; re-plan next interval. Safe fallback to last-good static config on infeasibility.

**7.4 Stability/■ (depth).** State the control-loop stability condition (don't oscillate placement): hysteresis on layer toggles + minimum dwell time on K changes (scale-out is a slow actuator). Report sensitivity to control interval.

*WFQ delay bound (Parekh–Gallager) is used only for internal sanity, not claimed novel (Justitia).* 

---

## 8. Experiments

| Exp | RQ / Contribution | Setup | Success criterion | Figure |
|---|---|---|---|---|
| **E1** Characterization | RQ1/CN5 | direct, N=1..100, ≥3 impls | reproduce Rutgers/industry ranges, extend mixed-tier | F1, F2 |
| **E2** Model validation | RQ2/C-B | predict p99/β & bottleneck vs measured | within target (≤15–20%, else +correction) | F3 |
| **E3** Proxy overhead | gate | single agent, idle queue | p99 overhead <5ms (Go fallback if not) | T1 |
| **E4** Payload-semantic vs opaque | RQ4/C-C | FIFO vs opaque(HiveMind-style) vs payload-semantic | ≥ opaque on session-SLO + less backend overload | F4 |
| **E5** Contention migration | RQ5/C-B/CN3 | scale K=1..8 over fixed Postgres | demonstrate migration + model predicts knee | F5 |
| **E6** Cross-layer placement (controller) | **RQ3/C-A/CN1** | QPC vs all static placements {MCP,API,scale-out,combos} under fixed budget | QPC ≥ best static across regimes; quantify gain | **F6 (headline)** |
| **E7** Adaptation under shift | RQ6/C-D | inject workload/tool-mix shifts; QPC-MPC vs static vs (stretch) bandit | MPC holds SLO where static drops; report convergence | F7 |
| **E8** Simulator calibration + scale | RQ7/C-E | calibrate to testbed; sweep 1000s agents, multi-backend, isolation | sim within target error; reveal large-scale trends | F8, F9 |
| **E9** Starvation-freedom | fairness | saturating int+batch +background | ≥ θ_min always | T2 |

3–5 reps, randomized order, fixed seeds, 95% bootstrap CIs.

---

## 9. Technology stack

| Concern | Choice | Note |
|---|---|---|
| Data-plane proxy | Python 3.13 + FastAPI, **Go fallback (G3 gate)** | port hot path if overhead fails |
| Scheduler | true WFQ (WF2Q+) | controller-set weights |
| State | Redis (Lua, sorted sets) | atomic |
| Shared backend | PostgreSQL + rate-limited API stub | the contended resource |
| API comparator | HiveMind (MIT) | honest CN1 arm |
| MCP servers | FastMCP(Py), Node, Go | ≥3, stateless |
| Estimator | numpy/scipy, `ruptures` (change-point) | drift detection |
| Queueing model | custom QNA/fixed-point solver | fast, callable per interval |
| Optimizer/MPC | OR-Tools (or Gurobi acad. license) | MILP per interval + horizon |
| Learning (stretch) | contextual bandit / RL (Stable-Baselines3) | comparison to MPC |
| Simulator | SimPy (DES) | calibrated twin |
| Orchestration | Kubernetes (kind/k3s or campus cluster) | scale-out actuator |
| Net emulation | tc / Chaos Mesh | latency/loss |
| Metrics/traces | Prometheus, Grafana, Parquet, pandas | standard |
| Stats | scipy (Mann–Whitney, bootstrap), Cliff's δ | rigor |
| Repro | Docker Compose (dev) + Helm (cluster) | artifact badge |

No GPU (LLM inference modeled as parameterized delay/cost; real GPU layer = future work).

---

## 10. Repository structure

```
mcp-qos/
├── dataplane/    (proxy: classifier, cost_model, token_bucket, wfq, backend_admission,
│                  slo_monitor, retry_coalesce, decomposer, forwarder)
├── control/      (estimator.py, qnetwork_model.py, qpc_controller.py (MPC),
│                  optimizer.py (OR-Tools), learner_bandit.py (stretch), policies.py)
├── comparators/hivemind/                 # MIT, API-layer arm (E6)
├── backends/ (postgres/, api_stub/)
├── mcp_servers/ (fastmcp_py/, node_sdk/, go_server/)
├── load_generator/ (sessions.py, profiles.py, shift_generator.py, runner.py)
├── simulator/    (des_model.py, calibrate.py, sweeps.py)          # C-E
├── deploy/       (docker-compose.yml, helm/, k8s manifests, chaos/)
├── analysis/     (plot_*.py for F1..F9, stats.py)
├── experiments/  (e1..e9 scripts, configs, seeds)
├── paper/figures/
└── README.md
```

---

## 11. Phases — critical path + stretch, with gates

> **Critical path (CP)** = the must-have thesis (testbed + model + controller + CN2 + sim calibration). **Stretch (S)** = full learning/bandit, federation, isolation, large sweeps. CP ≈ 6 months full-time; S extends to ~8–9.

| Phase | Weeks | Scope | Deliverable | Gate |
|---|---|---|---|---|
| **P0 Setup & spec** | 1–2 | k8s/Compose skeleton; vendor HiveMind; stateless round-trip | stack boots; req→LB→server→Postgres | **G0** stateless works |
| **P1 Characterization (CP)** | 2–5 | decomposer, load gen, ≥3 servers, shared backend; E1 | F1,F2 + reproduce known ranges | **G1** reproduce industry/Rutgers result |
| **P2 Data-plane proxy + CN2 (CP)** | 5–9 | classifier/cost/effect, token bucket, backend admission; E3, E4 | F4, T1; cost-model accuracy report | **G2** overhead <5ms (else Go) |
| **P3 Queueing model (CP)** | 9–12 | QNA solver, parameterize from E1; E2, E5 | F3, F5; model error term; knee | **G3** model error ≤ target (or +correction) |
| **P4 QPC controller (CP, headline)** | 12–17 | estimator + MPC + OR-Tools optimizer + k8s scale actuator; E6 | **F6** controller vs static | **G4** QPC ≥ best static in ≥1 regime (interesting in all) |
| **P5 Simulator (CP)** | 17–20 | SimPy twin, calibrate to testbed; E8 (calibration) | F8; sim-vs-testbed validation | **G5** sim within target error |
| **P6 Learning under shift (S)** | 20–24 | shift generator; MPC vs static vs bandit; E7 | F7; convergence/adaptation | **G6** MPC holds where static drops |
| **P7 Scale/federation/isolation (S)** | 24–28 | large sweeps, multi-backend, cross-tenant; E8 (sweeps), E9 | F9, T2; isolation findings | — |
| **P8 Write-up + artifact (CP)** | 28–32 | thesis + paper; Helm artifact; **scoop-check re-run** | thesis draft + repo | **G7** stats cited, "first" scoped, artifact reproduces |

```mermaid
gantt
    title Advanced MSc Thesis (critical path solid, stretch dotted)
    dateFormat YYYY-MM-DD
    section Core
    P0 Setup            :p0, 2026-07-01, 14d
    P1 Characterization :p1, after p0, 21d
    P2 Proxy+CN2        :p2, after p1, 28d
    P3 Queue model      :p3, after p2, 21d
    P4 QPC controller   :p4, after p3, 35d
    P5 Simulator        :p5, after p4, 21d
    P8 Write-up         :p8, after p5, 28d
    section Stretch
    P6 Learning shift   :p6, after p5, 28d
    P7 Scale/federation :p7, after p6, 28d
```

---

## 12. Statistics & reproducibility
3–5 reps/condition; randomized order; recorded seeds. Mann–Whitney U on per-minute compliance; bootstrap 95% CIs on percentiles; Cliff's δ effect sizes. Model + controller validated on **held-out** configs (no fitting on the test set). Sensitivity: tool-latency profiles, read/write mix, control interval, budget. Reproducibility: pinned lockfiles, seeded workloads; `docker compose up` (single node) and `helm install` (cluster) reproduce all figures; traces + sim configs released; target ACM "Reproduced" badge.

---

## 13. Risk register

| # | Risk | L | Impact | Mitigation |
|---|---|---|---|---|
| R0 | **Scope: "all four" overruns 6 months** | **High** | High | CP/stretch split; P6–P7 are stretch; thesis is complete at P5+P8 |
| R1 | Someone extends HiveMind→MCP or publishes cross-layer placement first | Med | High | Lead with C-A controller + C-B model (hard to scoop); workshop short paper early; hedge claims |
| R2 | Proxy overhead >5ms | Med | High | G2 → Go/Rust hot path |
| R3 | Queueing model error too high | Med | Med | report + empirical correction; model still frames the controller |
| R4 | QPC unstable / oscillates placement | Med | High | hysteresis + min dwell time + safe static fallback; report stability sensitivity |
| R5 | Cost/effect prediction weak | Med | Med | EWMA fallback; effect class from MCP annotations |
| R6 | Sim-to-real gap large | Med | Med | use sim for trends not absolute claims; validate on held-out configs |
| R7 | Learning (bandit/RL) doesn't beat MPC | Low-Med | Low | MPC is the default; bandit is a *comparison*, negative result is fine |
| R8 | Placement gain marginal vs static | Med | Med→High | **designed-in**: reframe as *when placement is trivial*; attribution + model still stand |
| R9 | CN1/CN2 scooped by unseen paper | Med | High | re-run §16 scoop-check before submission; claims hedged; measurement is fallback value |
| R10 | k8s scale actuator too slow/flaky | Low | Med | model scale-out delay explicitly; fall back to fixed-K placement experiments |

---

## 14. Resources
- **Cluster:** 3–5 nodes (8 vCPU/16–32 GB) via campus k8s, kind/k3s, or cloud. CP runs on 3; large sweeps (P7) prefer 5 or lean on the simulator.
- **Cloud:** ~$500–2,500 over 8 months. **No GPU.**
- **Licenses:** OR-Tools (free) or Gurobi (free academic).
- **Software:** all open-source (FastAPI, Redis, Postgres, FastMCP, Node/Go SDKs, HiveMind, SimPy, OR-Tools, k8s/Helm, Prometheus/Grafana, scipy/pandas, ruptures, Stable-Baselines3).

---

## 15. Go / No-Go gates
G0 stateless round-trip · G1 reproduce known result · G2 overhead<5ms · G3 model error≤target · **G4 QPC ≥ best static (interesting in all branches)** · G5 sim within error · G6 MPC beats static under shift (stretch) · G7 stats cited + "first" scoped + scoop-check re-run + artifact reproduces. Any No-Go → the documented fallback (Go port, correction factor, reframe to "when placement is trivial", sim-for-trends-only, etc.).

---

## 16. Thesis structure, scoop-check & figures

**German MSc thesis chapters:** 1 Introduction (problem, RQs, contributions C-A..C-E) · 2 Background (MCP, stateless spec, QoS/queueing, MPC) · 3 Related Work (§3, honest positioning) · 4 System Model & Problem Formulation (§7: queueing model + placement optimization) · 5 Design (data plane + control plane + simulator) · 6 Implementation · 7 Evaluation (E1–E9, F1–F9) · 8 Discussion & Limitations (single backend types, synthetic latencies, client header requirement, sim-to-real, scoop-check is a snapshot) · 9 Conclusion & Future Work (real GPU-layer arm, federation proofs).

**Pre-submission scoop-check (re-run; snapshot ≠ proof):** arXiv + ICPE/Middleware/EuroSys/USENIX/ASPLOS/NSDI/SIGCOMM for: `cross-layer QoS placement agent stack`; `MCP QoS/SLO/scheduling controller multi-agent`; `where to enforce SLO tool vs API vs scale-out`; `queueing model agent tool serving placement`; `effect-aware tool-call scheduling shared backend`. If a direct scoop appears → demote the claim, lean on the model + controller + measurement.

**Figure manifest:** F1 degradation (CN5) · F2 decomposition (CN5) · F3 model-vs-measured (C-B) · F4 payload-semantic vs opaque (CN2) · F5 contention migration + knee (CN3) · **F6 controller vs static placement, layer×regime (C-A, headline)** · F7 adaptation under shift (C-D) · F8 sim calibration (C-E) · F9 large-scale/federation sweep (C-E) · T1 overhead · T2 starvation.

**Discipline:** no single outcome sinks the thesis — if the controller beats static, C-A wins; if static wins, the *attribution + model + migration* (C-B/CN1/CN3) are the finding; the simulator and testbed are contributions regardless. Hold the gates; keep the "appears open" hedge.

---

## 17. Verified source index

| Work | ID |
|---|---|
| Rutgers — Network & Systems Perf. Characterization of MCP-Enabled LLM Agents | arXiv:2511.07426 |
| HiveMind — OS-Inspired Scheduling for Concurrent LLM Agent Workloads | arXiv:2604.17111 |
| Justitia — Fair & Efficient Scheduling of Task-parallel LLM Agents | arXiv:2510.17015 |
| PROSERVE — Unified Multi-Priority Request Scheduling for LLM Serving | arXiv:2512.12928 |
| Scheduling the Unschedulable — Black-Box LLM Inference at Scale | arXiv:2604.06970 |
| SLO-Aware Scheduling for LLM Inferences | arXiv:2504.14966 |
| FairBatching | arXiv:2510.14392 |
| DynamoLLM (HPCA 2025) | arXiv:2408.00741 |
| AgentSLA — Towards a Service Level Agreement for AI Agents | arXiv:2511.02885 |
| NetMCP — Network-Aware MCP Platform (SONAR) | arXiv:2510.13467 |
| Atomix — Transactional Tool Use for Reliable Agentic Workflows | arXiv:2602.14849 |
| CONCUR — Congestion-Based Concurrency Control (agentic batch inference) | arXiv:2601.22705 |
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
| Niyama/QoServe; PolyServe; SLOs-Serve; SCORPIO | Microsoft Research / arXiv (multi-SLO LLM serving) |
| Parekh & Gallager — GPS/WFQ delay bounds | IEEE/ACM ToN, 1993 |
| Lusser's law (series reliability = Π p_i) | reliability engineering, 1950s |

---

*Status: advanced MSc thesis plan (all four depth axes), post-PIVOT, post-scoop-check (June 2026). Single consolidated document. Depth, not overclaim; claims hedged; re-verify §16 before submission.*
