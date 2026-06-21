# MCP-QoS — Senior Research Scientist / Reviewer Assessment

> Role: Senior Research Scientist · ICPE/USENIX/EuroSys reviewer · PhD advisor
> Date: 2026-06-21
> Scope: Brutally honest, literature-grounded assessment of the MCP-QoS project documents.
> Every load-bearing claim below was verified against live primary sources (arXiv, vendor blogs, the MCP spec blog).

---

## BOTTOM LINE: **PIVOT**

The problem area is real and timely, but the project as written in `Implementation.md` rests on a novelty claim — "first to characterize MCP under load," "zero academic competition," "novel QoS framework" — that is **already false in three independent, verifiable ways**. The genuinely novel residue is narrow (session-level SLO composition + dynamic tiering). The headline mechanisms (WFQ, token bucket, Parekh–Gallager bounds, adaptive throttle, transparent proxy) are all established and recently re-published in the immediately adjacent LLM-serving layer. There is a defensible paper here — but it is a **measurement-and-model** paper with honest positioning, not the "novel QoS framework with no competition" paper the documents describe.

**Meta-observation:** the repo contains two contradictory self-assessments.
- `Implementation.md` + `MCP (Model Context Protocol).md` = the **marketing-novelty** version ("zero academic competition," "Novelty=10/10," "first published data"). **Wrong.**
- `FULL RESEARCH-GROUNDED ANALYSIS` + `lr.md` = the **honest** version, largely **correct**. Keep these; discard the marketing framing.

---

## TASK 1 — Structured Understanding

| Dimension | What the documents propose |
|---|---|
| **Research problem** | MCP designed single-agent→single-server; in production N agents hit shared servers → head-of-line blocking, SLO collapse, no tenant isolation. Uncharacterized, unenforced. |
| **Research gap** | (a) No published P99 degradation curves vs concurrent agent count; (b) no formal SLO definition for MCP tool providers; (c) no QoS enforcement layer for MCP. |
| **Claimed novelty** | "First" characterization; "first" formal SLO model w/ session composition; transparent proxy enforcement; dynamic session-context tiering; Parekh–Gallager at tool-protocol layer; per-component latency decomposition. |
| **Architecture** | Transparent FastAPI+Redis proxy between unmodified agents and unmodified MCP server. Pipeline: Classifier → Token Bucket → WFQ Scheduler → SLO Monitor → Adaptive Throttle + latency decomposer. Three tiers (interactive/batch/background, weights 8/5/1). |
| **Implementation** | Python 3.13 + FastAPI, Redis (Lua token bucket, sorted-set WFQ), FastMCP server, asyncio/httpx load generator, Prometheus/Grafana, Docker Compose. Single laptop, no GPU. |
| **Experimental methodology** | 6 experiments: (1) baseline degradation N=1..100; (2) proxy overhead <5ms; (3) SLO compliance baseline vs rate-limit vs full QoS; (4) adaptive recovery; (5) starvation-freedom; (6) Parekh–Gallager validation (<15% error). Mann–Whitney U. |
| **Mathematical model** | Per-call SLO `P[L ≤ τ_π] ≥ α_π`; session SLO over summed sequential latencies; starvation throughput floor; compliance-rate metric; Parekh–Gallager WFQ delay bound. |
| **Evaluation plan** | Expected: interactive compliance 62%→99%, batch 71%→95%, proxy overhead <3ms P99, 8–12× P99 degradation 1→50 agents. |
| **Publication targets** | ICPE 2027 primary, Middleware 2027 secondary; characterization as workshop/short for priority. |
| **Risks (as documented)** | Scooped; loose model; overhead >5ms; unverified stats; limited diversity. Honest doc adds: stateless-spec break, uncited "20/22," TM Dev Lab scoop, missing PROSERVE, DRR-vs-WFQ mismatch. |

---

## TASK 2 — Claim Audit (verified against live sources)

Verdict key: **A** proven · **B** partial · **C** unsupported · **D** incorrect · **E** already solved elsewhere.

| # | Claim | Evidence | Contradicting | Verdict |
|---|---|---|---|---|
| 1 | "No work has characterized MCP under concurrent load — first degradation curves" | TM Dev Lab MCP Benchmark **v1+v2** (Feb 2026, 3.9M req, 15 impls) reports **P50/P90/P95/P99 under concurrency**; digitalapplied 100-server study (Apr 2026): P50 320ms / P95 1,840ms / P99 6,200ms, pass-rate-vs-concurrency to 32; Medium "Python is 93× slower" MCP benchmark | TM Dev Lab; digitalapplied; Medium | **D** (as stated) / **B** (if "first *peer-reviewed*") |
| 2 | "Zero academic competition, June 2026" | Adjacent arXiv work dense | Justitia 2510.17015; PROSERVE 2512.12928; Scheduling-the-Unschedulable 2604.06970; SLO-Aware 2504.14966; FairBatching 2510.14392; DynamoLLM HPCA'25 | **D** |
| 3 | "First formal SLO model for tool providers" | AgentSLA 2511.02885 = ISO-25010 SLO DSL for agents; digitalapplied "MCP Reliability Metrics: SLO Design Framework"; MCP best-practice guides recommend p95 + error budgets/tool | AgentSLA; digitalapplied; MCP best practices | **B** (only session-composition + MCP binding is new) |
| 4 | "Parekh–Gallager never applied at agent tool layer" | Justitia applies **virtual-time fair queuing w/ bounded worst-case delay** to task-parallel LLM agents (vLLM), 57.5% > VTC | Justitia 2510.17015 | **E** (collapses to "different layer") |
| 5 | "Transparent proxy, no server mod, is novel/deployable" | Commercial MCP gateways (Bifrost, Tyk, Kong, Cloudflare Portals, MintMCP, TrueFoundry, Pomerium) already proxy + rate-limit + policy; Scheduling-the-Unschedulable = client-side control vs **black-box API** | Commercial gateways; 2604.06970 | **E** (concept) / **B** (specific WFQ+SLO+tier integration) |
| 6 | "Dynamic session-context tier reclassification is novel" | Not found elsewhere; PROSERVE uses *static* client priority | (none direct) | **A/B** (strongest surviving novelty, but minor) |
| 7 | "Per-component latency decomposition unpublished" | No academic per-component MCP breakdown found; TM Dev Lab does latency-by-impl only | TM Dev Lab (partial) | **B** |
| 8 | "97M downloads, 13,000 servers" | Moving target: ~110M (Apr 2026 keynote), official registry ~10k, census ~17k; "13,000" between sources | conflicting counts | **B** (right scale, wrong precise numbers) |
| 9 | "Production incident: 20/22 failed at 20 connections" | Searched explicitly — **no source found** | no citation exists | **C** (remove or source) |
| 10 | "DynamoLLM is wrong-layer (GPU), orthogonal" | Verified: DynamoLLM HPCA'25 (2408.00741) = GPU energy/freq SLO | — | **A** (valid differentiation) |
| 11 | "8–12× P99 degradation 1→50" (expected) | Plausible (digitalapplied P95=5.7×P50) but **unmeasured** | — | **C** until measured |
| 12 | "Proxy overhead <3ms P99" | Prediction; TM Dev Lab Python/FastMCP ceiling ~259 RPS (session overhead) | TM Dev Lab Python ceiling | **C** (risky) |
| 13 | "Stateless-spec change doesn't affect design" (implicit) | MCP **2026-07-28** RC removes `Mcp-Session-Id` + protocol session; any request → any instance | blog.modelcontextprotocol.io; dev.to | **D** (breaks classifier as designed) |

**Audit summary:** one headline claim is outright incorrect (first characterization), one is indefensible (zero competition), three are "different-layer" reframings of solved ideas, two-and-a-half are genuinely novel but minor. One key motivating statistic is uncited. The design has a confirmed correctness break against the current protocol spec.

---

## TASK 3 — Deep Literature Review

### Related-Work Matrix (all rows verified to exist)

| Work | Layer | SLO/QoS | Scheduling mechanism | Multi-agent | MCP-specific | Threat |
|---|---|---|---|---|---|---|
| **Justitia** (2510.17015) | LLM inference (vLLM) | bounded worst-case delay | virtual-time fair queuing | yes | no | **High** — owns WFQ+bound theory |
| **PROSERVE** (2512.12928) | LLM serving | multi-priority SLO, service-gain max | two-tier scheduler | yes | no | **High** — owns formal multi-priority SLO |
| **Scheduling the Unschedulable** (2604.06970) | client-side / black-box LLM API | deadline satisfaction | adaptive DRR + ordering + overload | yes | no | **High** — proxy-equivalent architecture |
| **SLO-Aware Scheduling** (2504.14966) | LLM inference | per-request SLO | SLO-aware scheduling | yes | no | Medium |
| **FairBatching** (2510.14392) | LLM inference (token batch) | fairness + SLO | fairness-aware batching | yes | no | Medium |
| **DynamoLLM** (HPCA'25, 2408.00741) | GPU energy | SLO + energy | freq/parallelism/scale | yes | no | Low (orthogonal) |
| **AgentSLA** (2511.02885) | spec/DSL | SLO/SLA model (ISO 25010) | none | no | partial (A2A) | **High** — owns SLO formalization |
| **NetMCP** (2510.13467) | MCP routing | network QoS | SONAR semantic+net routing | between servers | yes | Medium (routing ≠ scheduling) |
| **MCPSecBench / Securing MCP** (2508.13220 / 2512.06556) | MCP security | — | — | — | yes | Low (orthogonal) |
| **TM Dev Lab benchmark** (industry, Feb 2026) | MCP server perf | p50–p99 by impl | — | partial | yes | **High** — scoops "first measurement" |
| **digitalapplied** (industry, Apr 2026) | MCP reliability + "SLO framework" | pass-rate, percentiles, SLO design | — | conc.≤32 | yes | **High** — scoops reliability + SLO framing |
| **Commercial gateways** (Bifrost/Tyk/Kong/Cloudflare/MintMCP) | MCP proxy | rate-limit, quotas, observability | per-tool/user limits | yes | yes | Medium-High (scoops proxy concept) |
| **Parekh & Gallager** (1993, GPS/WFQ) | networking theory | delay bounds | WFQ | n/a | no | foundational (not novel) |

### Competitive landscape (the honest map)
- **Theory layer:** WFQ + bounded delay = Parekh–Gallager (1993), re-applied to LLM agents by **Justitia (2025)**. Cannot claim the theory.
- **SLO-formalization layer:** **AgentSLA + PROSERVE (2025)**. Cannot claim "first formal SLO for agents."
- **Proxy/black-box scheduling layer:** **Scheduling the Unschedulable (2026)** + commercial gateways. Cannot claim "first transparent enforcement."
- **MCP measurement layer:** **TM Dev Lab + digitalapplied (2026)**. Cannot claim "first measurement."

### Gap analysis (what is *actually* unoccupied)
1. **Multi-agent, mixed-tier concurrent load on a shared MCP server** with controlled tool-latency profiles + degradation-cliff localization (TM Dev Lab measured single-server throughput *by language*, not mixed-tier contention). **Open.**
2. **Session-level SLO composition** across sequential tool calls (vs independent-request assumption everywhere else). **Open.**
3. **Per-component latency decomposition** of MCP calls in a controlled testbed. **Mostly open** academically.
4. **Whether QoS scheduling even helps** vs the protocol's own stateless scale-out + dominant *reliability* failure modes (schema 38%, timeout 24%, auth/quota 19%). **Open and under-asked.**

### Novelty comparison
Everything labeled "novel" either (a) exists at the adjacent LLM-inference layer, (b) exists in commercial MCP tooling, or (c) is 30-year-old networking theory — **except** session-composition SLOs, dynamic session-context tiering, and component decomposition, which are real but small.

---

## TASK 4 — The 20 Strongest Reviewer Attacks (+ fixes)

1. **"First characterization is false — TM Dev Lab & digitalapplied already published MCP latency-under-concurrency."** → Reframe to "first *peer-reviewed, multi-agent mixed-tier* characterization with component decomposition + controlled tool-latency profiles." Cite both; tabulate what they did *not* measure.
2. **"This is Justitia at a different layer."** → State openly; delta = session-composition + protocol layer (no GPU), not the WFQ theory.
3. **"PROSERVE already formalized multi-priority SLO scheduling."** → Cite; differentiate on *dynamic* tiering + session composition + tool-call (not token) granularity.
4. **"Scheduling the Unschedulable already does client-side allocation/ordering/overload vs a black box — same architecture."** → Acknowledge; delta = MCP semantics + the measurement study, not the control architecture.
5. **"MCP latency is dominated by the tool (DB/API), not the protocol — QoS can't speed up a slow DB."** → Concede; reframe value as *isolation/prioritization under contention*; quantify schedulable vs irreducible P99 (that's what decomposition is for).
6. **"2026-07-28 stateless spec removes sessions — classifier doesn't run on current MCP."** → Redesign around `X-Agent-Tier` header + rate-based fallback; drop the "no-client-modification" claim.
7. **"Stateless spec enables round-robin scale-out — why schedule instead of scale out?"** → Strongest conceptual attack. Answer: contention reappears at the *shared backend tool* (one DB, one rate-limited API) regardless of MCP instance count; show empirically or lose the motivation.
8. **"'20/22 failed' is uncited."** → Remove; use digitalapplied's verified reliability-compounding numbers.
9. **"Synthetic tool latencies don't reflect production."** → Parameterize from digitalapplied/TM Dev Lab distributions; show qualitative invariance.
10. **"You test one server."** → Test ≥3 implementations (FastMCP/Node/Go); the docs promise four — actually do it.
11. **"DRR vs WFQ mismatch — Parekh–Gallager doesn't apply to DRR."** → Implement true WFQ *or* use DRR's own (weaker) bounds; don't mix.
12. **"Where's the model? Is the bound tight or vacuous?"** → Exp 6 must report measured-vs-predicted with a real error term; <15% is a claim, not a result.
13. **"Proxy overhead <3ms is a prediction; Python/FastMCP is the slow path."** → Measure first (Month-2 gate); if Python can't hit it, report honestly or switch to Go/Rust.
14. **"Compliance numbers (62%→99%) are fabricated expectations."** → Mark as hypotheses; paper stands on measured results, not a pre-filled abstract table.
15. **"Three tiers are arbitrary; weights 8/5/1 unjustified."** → Derive weights from SLO targets via the model, or run a sensitivity study.
16. **"No real agent workload — Task2MCP is a recommendation dataset, not a load trace."** → Generate traces from instrumented LangGraph/AutoGen, or scope honestly to synthetic.
17. **"Fairness via Jain/WFQ is textbook; what's the research question?"** → Make the RQ *empirical* (does scheduling recover MCP SLOs vs scale-out, and by how much?), not "we implemented WFQ."
18. **"Adaptive throttle = standard PID; stability not analyzed."** → Add hysteresis/stability analysis or drop the novelty claim.
19. **"Commercial gateways already do priority rate-limiting — what do you add?"** → The measurement + formal model + open reproducible testbed.
20. **"Why ICPE/EuroSys not a workshop?"** → Measurement+model fits ICPE; a full systems venue needs deeper algorithmic novelty you don't have. Target accordingly.

---

## TASK 5 — True Novelty (academic, not marketing)

| Contribution | Classification | Why |
|---|---|---|
| Session-level SLO composition over sequential tool calls | **Novel (minor)** | Absent from AgentSLA/PROSERVE/Justitia (all request-independent). |
| Dynamic session-context-aware tier reclassification | **Novel (minor)** | Not located elsewhere; a twist on dynamic priority. |
| Per-component latency decomposition of MCP calls (controlled testbed) | **Incremental** | Not published academically; TM Dev Lab partly covers it. |
| Multi-agent *mixed-tier* degradation characterization + cliff localization | **Incremental** | Industry measured adjacent things; controlled mixed-tier framing is new but partly scooped. |
| Formal MCP SLO model (per-call + tiers) | **Incremental** | AgentSLA + digitalapplied SLO framework exist; MCP-binding is the delta. |
| Transparent WFQ+token-bucket+adaptive QoS proxy for MCP | **Known** | Mechanisms 30 yrs old; commercial gateways + Scheduling-the-Unschedulable cover the pattern. |
| Parekh–Gallager bound at tool layer | **Known / Already solved** | Justitia did WFQ+bound for LLM agents. |
| Token bucket / priority queue / Prometheus observability | **Known** | Textbook. Do not claim. |

**Honest one-line novelty:** *"A controlled, reproducible measurement of how a shared MCP server degrades under mixed-tier multi-agent load, plus a session-composition SLO formalism, validated by a proof-of-concept proxy."* Incremental-but-publishable. The "novel QoS framework" framing is not.

---

## TASK 6 — Final Research Direction

**Recommendation: B + a slice of C — a Measurement-Driven Characterization Study with a Session-Aware SLO Model, with the proxy demoted from "the contribution" to "validation/enforcement proof-of-concept."**

- **Not A (novel framework):** dies on Justitia + PROSERVE + Scheduling-the-Unschedulable + commercial gateways.
- **Not D (platform):** too broad for one team in 7 months; competes with funded labs; no moat.
- **Not E (entirely different):** unwarranted — the measurement gap is real and MCP is hot. Pivot the *framing*, not the area.
- **Why B:** measurement studies are hardest to scoop, are where ICPE rewards "first rigorous data," and are where the real gap lives (mixed-tier contention + session composition + decomposition + "does scheduling beat scale-out?"). The proxy stays as the *instrument* that proves enforcement and quantifies the schedulable fraction of tail latency.

---

## TASK 7 — Final Paper Design

**Title:** *"How Bad Is It, Really? An Empirical Characterization of Model Context Protocol Tool-Serving under Multi-Agent Concurrency, with a Session-Aware SLO Model."*

**Abstract (honest version):**
> The Model Context Protocol (MCP) connects LLM agents to external tools at scale, yet its behavior under concurrent multi-agent load is undocumented in peer-reviewed work. Industry benchmarks report single-server throughput by implementation language, and adjacent research schedules LLM *inference*, but none characterizes a *shared MCP server under mixed-tier agent contention*, nor formalizes what an SLO means across an agent's sequential tool calls. We present (1) a controlled measurement study across N=1–100 concurrent agents and three implementations, decomposing latency into serialization, queuing, execution, and parsing, and locating the degradation cliff; (2) a session-aware SLO model that composes per-call SLOs over sequential calls and defines dynamic, context-aware priority tiers; and (3) a transparent proxy that enforces these SLOs with no server modification, used to quantify the *schedulable fraction* of tail latency. We further ask whether scheduling, protocol-level stateless scale-out, or reliability fixes contribute most to SLO attainment. Across our testbed, [measured numbers], showing [honest result]. Code and traces are released for reproducibility.

**Research questions:**
- **RQ1:** How does MCP P50/P95/P99 degrade 1→100 concurrent agents on a shared server, and which component dominates the tail at scale?
- **RQ2:** How much of tail latency is *schedulable* (reorderable by priority) vs irreducible (tool execution)?
- **RQ3:** Does a session-aware SLO + WFQ proxy improve mixed-tier compliance vs (a) FIFO, (b) per-agent rate-limit, (c) stateless scale-out?
- **RQ4:** Under the 2026-07-28 stateless spec, does contention migrate from the MCP server to the shared backend tool?

**Hypotheses:** H1 non-linear P99 with a cliff; H2 at high N queuing dominates the tail and is schedulable; H3 session-aware scheduling recovers interactive SLOs at a quantified batch/background cost; H4 scale-out helps protocol-bound but not backend-bound contention.

**Contributions, ranked by strength:**
1. **(Strongest) Measurement study** — multi-agent mixed-tier degradation + component decomposition + cliff localization + reproducible testbed. Hardest to scoop.
2. **Session-composition SLO model** — the one clean conceptual novelty.
3. **Schedulable-fraction analysis (RQ2/RQ4)** — the honest scientific question that separates this from "we built WFQ."
4. **(Weakest, demoted) The proxy** — proof-of-concept enforcement, positioned vs commercial gateways + Scheduling-the-Unschedulable.

---

## TASK 8 — Final Architecture

```
                         +------------------ MEASUREMENT PLANE -------------------+
                         |  Component Decomposer -> Trace store -> Analysis        |
                         |  (serialize|queue|exec|parse, per request, ns clocks)   |
                         +---------------------------------------------------------+
                                              ^ (taps every stage)
 Agents (unmodified*)                         |
  [ Interactive ]   X-Agent-Tier hdr   +------+--------------- MCP-QoS PROXY ---------------+     [ MCP server(s) ]
  [ Batch       ] ------------------->  | 1 Classifier  (header + rate-based fallback)        | --> | stateless,     | --> shared backend
  [ Background  ]   (stateless spec:    | 2 Token bucket (Redis Lua, per agent)               |     | any instance   |     (DB / API)  <-- REAL contention
                     no Mcp-Session-Id) | 3 WFQ scheduler (true virtual-time, NOT DRR)        |     | round-robin    |
                                        | 4 SLO monitor  (sliding-window p99 per tier)        |     +----------------+
                                        | 5 Adaptive throttle (hysteresis on lower tiers)     |
                                        +-----------------------------------------------------+
                                                              |
                                                       Prometheus / Grafana
 *client must inject X-Agent-Tier -> "no client modification" claim is dropped.
```

**Key redesigns vs the documents:**
- **Classifier:** drop `X-MCP-Session-ID` (removed by 2026-07-28 spec). Use `X-Agent-Tier` + call-rate fallback. State the client-modification cost.
- **Scheduler:** commit to **true WFQ** (virtual-time) so Parekh–Gallager applies; do *not* implement DRR then cite WFQ bounds.
- **New first-class plane:** the **measurement/decomposition** plane is the product, not a side feature.
- **New target:** point the proxy at *multiple stateless instances over a shared backend* so RQ4 (contention migration) is testable.
- **Flows:** request → classify → token-bucket (enqueue if empty) → WFQ dequeue by virtual finish time → forward → record component timings → sliding-window p99 → on violation, adaptive-throttle lower tiers with hysteresis → export.

---

## TASK 9 — Final Implementation Plan

| Phase | Deliverables | Milestone (gate) | Risks | Expected outcome |
|---|---|---|---|---|
| **P1 — Testbed & honest baseline (wk 1–4)** | Docker-Compose stack; ≥3 MCP impls (FastMCP, Node, Go); load gen w/ 3 tier profiles; **component decomposer**; replicate TM Dev Lab/digitalapplied numbers | **Reproduce a known industry result** before claiming anything new | Can't reproduce → method wrong | Degradation curves + decomposition; validated instrument |
| **P2 — Stateless-spec redesign + proxy core (wk 5–8)** | `X-Agent-Tier` classifier + rate fallback; Redis Lua token bucket; **measured** proxy overhead | **Overhead actually <5ms P99 on Python**, else switch to Go/Rust | Python ceiling (~259 RPS) | Working transparent proxy w/ honest overhead |
| **P3 — True WFQ + SLO model (wk 9–12)** | Virtual-time WFQ; per-call + **session-composition** SLO formalism; Parekh–Gallager derivation | **Weight ratios verified empirically; model error measured** | DRR/WFQ confusion; vacuous bound | Validated scheduler + model w/ real error term |
| **P4 — The hard experiments (wk 13–18)** | Exp3 (FIFO vs rate-limit vs QoS vs **scale-out**); Exp4 recovery; Exp5 starvation; **RQ2 schedulable-fraction; RQ4 backend-contention** | **Result is interesting even if QoS *loses* to scale-out** | "scale-out wins" → still a paper, reframe | Quantified answer to "does scheduling matter for MCP?" |
| **P5 — Write + reproducibility + submit (wk 19–28)** | Paper w/ honest positioning vs Justitia/PROSERVE/Unschedulable/TM Dev Lab; public artifact; updated stats | **Every statistic has a live citation; "first" scoped to "first peer-reviewed"** | Overclaim relapse | ICPE/Middleware-ready submission + artifact badge |

---

## TASK 10 — Publication Readiness

Scored for the **pivoted (honest measurement+model)** version. The original "novel framework" version scores ~2–3 points lower on novelty everywhere.

| Venue | Novelty /10 | Tech depth /10 | Systems contribution /10 | Accept probability | Notes |
|---|---|---|---|---|---|
| **ICPE** | 5 | 6 | 6 | **40–55%** | Best fit: rewards rigorous measurement + analytical model + reproducibility; agentic systems is an explicit topic. |
| **Middleware** | 5 | 6 | 6 | **30–40%** | Proxy/middleware framing fits; reviewers hit "commercial gateways already do this." Lead with measurement. |
| **USENIX ATC** | 4 | 6 | 6 | **15–25%** | Likes practical systems + measurement, but "known mechanisms + industry benchmarked" risk; needs a surprising result. |
| **EuroSys** | 3 | 6 | 5 | **10–15%** | Needs deeper algorithmic/systems novelty; WFQ-on-MCP won't clear the bar. |
| **ASPLOS** | 2 | 5 | 4 | **5–10%** | Wrong layer — no architecture/hardware angle. Don't. |

**Recommended path:** workshop/short paper on the *measurement* first (priority + de-risk) → full **ICPE** (primary) / **Middleware** (secondary). Headline the "does QoS beat stateless scale-out and reliability fixes?" result — reviewers can't get it from any existing source.

---

## FINAL VERDICT: **PIVOT**

**Not GO:** The sales pitch — "first characterization, zero academic competition, novel QoS framework" — is false on all three counts, verified against live primary sources:
- *First characterization* → **scooped** by TM Dev Lab (Feb 2026, p50–p99, 15 impls) and digitalapplied (Apr 2026, percentiles + concurrency + an SLO framework).
- *Zero competition* → **Justitia** (WFQ + bounded delay for LLM agents), **PROSERVE** (multi-priority SLO scheduling), **Scheduling the Unschedulable** (client-side/black-box allocation+ordering+overload = your proxy's architecture), **AgentSLA** (SLO DSL for agents) all exist and are recent.
- *Novel mechanisms* → token bucket / WFQ / Parekh–Gallager / adaptive throttle are textbook; the transparent-proxy pattern is already commercial.
- Plus a **correctness break**: the 2026-07-28 stateless spec removes `Mcp-Session-Id`, breaking the classifier, and its scale-out rationale undercuts the "shared-server bottleneck" motivation.

**Not ABANDON:** A real, narrow, defensible gap survives — *peer-reviewed, multi-agent, mixed-tier* contention characterization, **session-level SLO composition**, **component decomposition**, and the under-asked question *"does scheduling even beat stateless scale-out and reliability fixes for MCP?"* MCP is heavily deployed and academically under-measured. A legitimate ICPE/Middleware measurement paper.

**PIVOT to:** a **measurement-and-model paper** — honest title, "first *peer-reviewed*" scoping, the proxy demoted to a validation instrument, explicit positioning against Justitia/PROSERVE/Scheduling-the-Unschedulable/TM Dev Lab/AgentSLA, the stateless spec handled head-on, and the schedulable-fraction / scale-out comparison as the headline. Target a workshop short paper for priority, then ICPE (primary) / Middleware (secondary). Drop EuroSys/ASPLOS/ATC as primary targets.

The repo already contains the seed of the right answer: `FULL RESEARCH-GROUNDED ANALYSIS` and `lr.md` are largely correct; `Implementation.md` and `MCP (Model Context Protocol).md` are overclaimed. **Discard the marketing-novelty framing, keep the honest positioning, rebuild around measurement.**

---

## Verified Source Index

| Work | ID / URL |
|---|---|
| Justitia: Fair and Efficient Scheduling of Task-parallel LLM Agents | arXiv:2510.17015 |
| PROSERVE: Unified Multi-Priority Request Scheduling for LLM Serving | arXiv:2512.12928 |
| Scheduling the Unschedulable: Taming Black-Box LLM Inference at Scale | arXiv:2604.06970 |
| SLO-Aware Scheduling for Large Language Model Inferences | arXiv:2504.14966 |
| FairBatching: Fairness-Aware Batch Formation for LLM Inference | arXiv:2510.14392 |
| DynamoLLM (HPCA 2025) | arXiv:2408.00741 |
| AgentSLA: Towards a Service Level Agreement for AI Agents (Jouneaux & Cabot) | arXiv:2511.02885 |
| NetMCP: Network-Aware MCP Platform (SONAR) | arXiv:2510.13467 |
| MCPSecBench | arXiv:2508.13220 |
| Securing the Model Context Protocol | arXiv:2512.06556 |
| TM Dev Lab — Multi-Language MCP Server Performance Benchmark v1/v2 | tmdevlab.com/mcp-server-performance-benchmark.html |
| digitalapplied — 100 MCP Servers Stress-Tested + SLO Design Framework | digitalapplied.com/blog/mcp-server-reliability-100-server-stress-test-study |
| MCP 2026-07-28 stateless spec release candidate | blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/ |
| Commercial MCP gateways (Bifrost, Tyk, Kong, Cloudflare Portals, MintMCP, TrueFoundry, Pomerium) | vendor docs / mintmcp.com / pomerium.com / tyk.io |
| Parekh & Gallager, GPS/WFQ delay bounds | IEEE/ACM ToN, 1993 |

---

# ADDENDUM — Deep Research Round 2 (Pre-Implementation Novelty Hunt)

> Date: 2026-06-21 (second pass). Purpose: before implementation, find *genuinely uncontested* novelty.
> Honest result: the agent-infrastructure QoS space **exploded in early–mid 2026**. Most attractive "novel" mechanisms now have papers. This addendum records what is **dead**, what **survives**, and the **three directions worth building**, each with the prior art it must beat. Verified against live sources.

## R2.1 — The decisive new competitor: HiveMind (arXiv 2604.17111, Apr 2026)

Verified abstract: *"a transparent HTTP proxy that applies five OS-inspired scheduling primitives — admission control, rate-limit tracking, AIMD backpressure with circuit breaking, token budget management, and priority queuing … zero modifications to existing agent code … evaluation across seven scenarios (5–50 concurrent agents) shows uncoordinated agents fail at 72–100% rates … HiveMind reduces failures to 0–18% … adds under 3ms of proxy overhead."* Motivating incident: *"3 of 11 parallel agents died from connection resets and HTTP 502 — a 27% failure rate."*

**This is the LLM-API-layer twin of the MCP-QoS proxy.** Same transparent-proxy design, same `<3ms` overhead, same 5–50-agent regime, even a near-identical motivating-incident shape to the (uncited) "20 of 22" claim. Implication:

- The **proxy mechanism contribution is now fully scooped** (at the API layer). Do not claim a "transparent QoS proxy with admission/backpressure/priority/retry" as novel.
- **But** HiveMind: (a) **never mentions MCP**, (b) treats requests to one provider as **fungible** (per-key token budgets) — it cannot read a typed tool call, (c) defines **no formal SLOs and no session model**, (d) **does not characterize MCP servers**. That is the residual gap.

## R2.2 — What deep research KILLED (do not claim as novel)

| Candidate (from Round 1 brainstorm) | Killed by | Verdict |
|---|---|---|
| Transparent QoS proxy (admission/backpressure/priority/retry, <3ms) | HiveMind 2604.17111 | **Scooped** (API layer) |
| Global retry-storm / metastable coordination | HiveMind ("transparent retry = most critical primitive"); mcp-backpressure (GitHub); Formal Metastable Failures 2510.03551 | **Scooped / known** |
| Online agent call-graph / critical-path scheduling | From-Agent-Loops→Structured-Graphs 2604.11378; Astraea 2512.14142; HexAGenT 2605.16637 | **Scooped** |
| Semantic coalescing / dedup of identical tool calls | Cortex/Asteria 2509.17360; ToolFusion (GitHub) | **Scooped** |
| Reliability compounding (session success = p^n) | **Lusser's law** (1950s); ReliabilityBench 2601.06112; "Science of AI Agent Reliability" 2602.16666 | **Known** |
| Idempotency-aware retry/admission | AWS Builders' Library, Temporal, many 2026 blogs + HiveMind transparent retry | **Known engineering** |
| Cost-from-arguments prediction (alone) | Speculative Tool Execution 2603.18897; Sherlock 2511.00330 | **Partly occupied** |

**Lesson (same trap as the original docs):** generating "novel ideas" optimistically reproduces the overclaiming failure. Every idea must be searched first. Six of seven died.

## R2.3 — What SURVIVES: three directions worth building

Surviving novelty lives only where MCP is **structurally different** from HiveMind's homogeneous LLM-API layer and from the GPU layer. Three directions survive, ranked by defensibility.

### N1 — Cross-layer QoS attribution: *"Where should agent QoS actually live?"* (STRONGEST — genuinely unowned)
Every layer now has its own scheduler: **GPU** (Justitia, DynamoLLM), **LLM-API** (HiveMind, PROSERVE, Scheduling-the-Unschedulable), **MCP routing** (NetMCP). **Nobody has measured the *relative* end-to-end SLO contribution of enforcing QoS at the MCP-tool layer vs the API layer vs simply scaling out.** A controlled cross-layer testbed that answers *"given a fixed budget, which layer's scheduler buys the most end-to-end SLO attainment, and when does the bottleneck sit at the tool backend where none of these reach?"* is a **measurement contribution that cannot be scooped without building the same cross-layer rig.**
- **Prior art to beat:** HiveMind (API layer only), Justitia (GPU only) — neither compares layers.
- **Why it's the headline:** it reframes the project from "yet another proxy" (dead) into the question the field has *not* asked. Hard to scoop, high reviewer interest.

### N2 — Payload-semantic, effect- & backend-aware MCP scheduling (MODERATE-STRONG — MCP-specific mechanism)
HiveMind schedules **opaque** API calls by per-key token budget. An MCP call is **typed JSON-RPC**: the proxy can read `tool name`, `method`, and arguments-against-schema *before* scheduling. Exploit three things HiveMind structurally cannot:
1. **Per-tool cost heterogeneity** — predict execution cost class from arguments (`LIMIT 10` vs full scan) and schedule on it.
2. **Side-effect class** — `read_file` is idempotent/deferrable/coalescable; `write_db`/`send_email` is not. Make admission/retry/coalesce decisions **effect-safe**.
3. **Shared downstream backend as the *real* contended resource** — 40 agents through 12 MCP instances may still hit **one Postgres**. Schedule to protect the *backend*, not just the protocol — invisible to a homogeneous-endpoint proxy.
- **Prior art to beat:** ToolFusion/Cortex (read payloads for *caching*, not *scheduling*); Speculative Tool Execution 2603.18897 (reads payloads for *speculation*); HiveMind (opaque). **Delta = using payload semantics + effect class to drive a QoS scheduler that protects the shared backend.** Cite all three; the scheduling use is the novel sliver.

### N3 — Backend-contention migration under the stateless spec (STRONG — timely, unowned)
The 2026-07-28 stateless spec makes MCP horizontally scalable behind round-robin LBs. Hypothesis: **scale-out doesn't remove contention, it *relocates* it from the MCP server to the shared tool backend.** Model + measure where the bottleneck moves as you scale instances over a fixed backend. **No one has measured this** (the spec is weeks old). Natural-experiment novelty.
- **Pairs with N1** as the "when does scale-out beat scheduling, and where does the bottleneck go?" result.

### N4 — Joint latency×success **enforceable** session SLO (KEEP, but honestly downgraded)
The success-compounding math is **Lusser's law (known)**. The only novel sliver: an **enforceable, joint latency-and-success SLO at the proxy** that uses N2's effect-awareness (retry idempotent failures to lift success p, without inflating effectful-call latency). Present as a *modeling* contribution built on known math, **not** as a novel insight about compounding.

## R2.4 — Revised novelty stance for the paper

> The mechanism war is lost — HiveMind/Justitia/PROSERVE own the schedulers. **Compete on the questions they didn't ask:** (1) *where* should agent QoS live (cross-layer attribution, N1); (2) what can a scheduler do *only because MCP calls are typed and effectful* (N2); (3) where does contention go when MCP scales out statelessly (N3). The proxy is the **instrument**, not the contribution. This is a measurement-and-model paper with a sharp, unowned research question — exactly the PIVOT direction, now hardened against the 2026 explosion.

## R2.5 — New verified sources (Round 2)

| Work | ID / URL | Relevance |
|---|---|---|
| HiveMind: OS-Inspired Scheduling for Concurrent LLM Agent Workloads | arXiv:2604.17111 | **Critical** — API-layer twin of the proxy; scoops the mechanism |
| From Agent Loops to Structured Graphs (scheduler-theoretic) | arXiv:2604.11378 | Scoops online agent-DAG/critical-path scheduling |
| Astraea: State-Aware Scheduling Engine for LLM Agents | arXiv:2512.14142 | Agent execution scheduling |
| HexAGenT: Workflow- & Heterogeneity-Aware Agentic Serving | arXiv:2605.16637 | Workflow-aware agent serving |
| Cortex/Asteria: Semantic cross-region caching for agentic tool access | arXiv:2509.17360 | Scoops semantic coalescing/caching |
| ToolFusion: semantic caching + single-flight coalescing for agent tools | github.com/HetanshWaghela/ToolFusion | Scoops coalescing (engineering) |
| Speculative Tool Execution (pattern-aware) | arXiv:2603.18897 | Partly occupies cost-from-args prediction |
| Sherlock: Reliable & Efficient Agentic Workflow Execution | arXiv:2511.00330 | Cost-aware verifier selection |
| ReliabilityBench: LLM Agent Reliability under stress | arXiv:2601.06112 | Reliability compounding already studied |
| Towards a Science of AI Agent Reliability | arXiv:2602.16666 | Reliability framing exists |
| Formal Analysis of Metastable Failures in Software Systems | arXiv:2510.03551 | Metastability formalized generally |
| mcp-backpressure (FastMCP backpressure/concurrency middleware) | github.com/nulone/mcp-backpressure | MCP backpressure already implemented |
| Lusser's law (series reliability = product of p_i) | reliability engineering, 1950s | Session-success compounding is not novel |
