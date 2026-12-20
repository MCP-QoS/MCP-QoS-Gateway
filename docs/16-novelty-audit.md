# 16 — Novelty Audit Report (Levels 1–10)

This chapter is the **evidence trail for the novelty claim**: the exact search scope, the
neighbour inventory, the feature matrix, the stress-tests, and the rejected-claims registry. It
is the auditable form of the positioning argued in
[14 — Related Work](14-related-work.md) and the paper's §7.4. Everything here was verified
against primary sources on **2026-08-08** (live sweeps + the reproducibility script in
`scripts/arxiv_sweep.py`). Re-run the sweep before submission — the field moves monthly.

> **Audit verdict (this pass): the novelty claim survives.** No system, product, patent, or
> paper was found that (a) operates at the MCP tool-serving layer, (b) identifies an *opaque
> external backend's* concurrency by **active probing**, and (c) **re-places** WFQ weights +
> per-backend admission caps online against an SLO objective. The neighbouring work splits
> cleanly into three layers — **inference serving** (vLLM, GPU), **agent orchestration** (OS /
> congestion metaphors), and **gateways** (static rate limiting / routing / auth) — none of which
> treats a bounded MCP tool backend as a schedulable resource whose capacity must be discovered.
> The strongest prior art on any *single* axis is **classical probe-based admission control**
> (RSVP/MBAC, 1990s) and a **2008 black-box capacity-estimation patent** — see §8, §10.

---

## 1. Audit metadata (Level 1 — scope)

| Field | Value |
|---|---|
| Auditor | MCP-QoS project (self-audit), external red-team pending (§12) |
| Date(s) | 2026-08-08 (all live sweeps) |
| Windows searched | arXiv: 2024-01-01 → 2026-08-08; products/patents/GitHub: as-of-date |
| Databases | arXiv API (scripted), Semantic Scholar Graph API, Google/DDG web, Google Patents/Patsnap (via web), GitHub (web), vendor docs |
| Reproducibility | `scripts/arxiv_sweep.py` replays the arXiv query set → `results/literature/arxiv_sweep.csv` (224 unique hits on record after this pass; the run itself returned 197 fresh + prior hits, **merge-on-rerun**, never clobbers) |
| Baseline doc | `docs/14-related-work.md`; paper §7.4 (`main.tex` ~line 1860) |

## 2. Search scope & queries (Level 1)

**arXiv (scripted).** 10 named queries, phrase-quoted, filtered to `cat:cs.*` where the topic is
CS-specific, window `submittedDate ≥ 2024-01-01`. Query strings are frozen in
`scripts/arxiv_sweep.py::QUERIES`. This pass: **224 unique hits on record** (the run returned
197 fresh + merged), every hit's title/abstract screened against the claim; the relevant subset
is annotated in §3.

| Query name | Intent | Hits | Notes |
|---|---|---|---|
| `mcp_tool_serving_qos` | QoS/sched/admission/proxy/gateway at the MCP layer | 34 | **Most valuable.** |
| `mcp_gateway_proxy` | any MCP gateway/proxy | 18 | Subsumed by the above (0 new). |
| `agent_admission_control` | admission control for LLM/agents | 22 | HiveMind, AgentRM, CONCUR, Execution Envelopes… |
| `agents_rate_limited_backends` | agents under rate-limited APIs/backends | 16 | HiveMind-adjacent. |
| `capacity_identification_probing` | capacity ID by probing | 17 | **Noise-heavy** — `capacity` is too broad; sharpen to `(concurrency OR admission) AND (probe OR identif*) AND (backend OR service)` next pass. |
| `tool_call_scheduling_slo` | tool-call scheduling / SLO / priority | 40 | SpecBox, HexAGenT, PASTE… |
| `slo_admission_serving` | SLO-aware serving with admission | 40 | Inference-layer cluster (SCORPIO, PROSERVE…). |
| `multiclass_queueing_mva` | multi-class queueing/MVA for LLM/agents | 9 | Theory anchors. |
| `agent_congestion_control` | congestion/AIMD for agents | 26 | Mostly network CC noise; CONCUR is the relevant one. |
| `gateway_admission_draft` | gateway admission/congestion | 2 | IETF gateway-admission draft space. |

**Web / products / patents / citations.** One-shot queries, URLs recorded inline in §4–§7.

## 3. Neighbour inventory (Level 2)

**A. MCP tool-serving layer (the turf).**
- **arXiv:2607.15593 — "Scalable LLM Agent Tool Access in the Cloud"** (Jul 2026). Cloud-scale MCP
  *gateway*: legacy-service integration, MCP-variant consolidation, access control, tool
  recommendation (hybrid retrieval), session-aware routing. 98% top-15 recall, 3000+ tools,
  8.9× faster selection. **No QoS on bounded backends** — no admission for backend concurrency,
  no capacity ID, no SLO objective. *Strong positioning data point: "MCP gateway exists; none
  schedules the backend."*
- **arXiv:2607.23933 — SpecBox** (Jul 2026). Speculative sandbox *preallocation* to hide
  cold-start in MCP agent serving; intent-driven prewarm + stochastic prefetch + **semantic
  result cache**. Cuts interactive tail (p99 −2.9×) via *latency hiding*, not QoS placement. The
  semantic cache is elision-adjacent (Paper-2 material, per `docs/14`). No capacity ID, no
  admission control, no SLO book.
- **arXiv:2510.13467 — NetMCP** (Oct 2025, already cited). Network-aware *tool routing* (pick a
  server by network/server state). Routing, not scheduling/admission; no capacity ID by probing.
- **arXiv:2605.24248 — Attested Tool-Server Admission** (May 2026). *Security* admission
  (trust/attestation), not load admission. Different axis — worth one sentence in the paper's
  trust discussion.
- **arXiv:2504.08999 — MCP Bridge** (Apr 2025). RESTful transport proxy; protocol translation.

**B. Concurrent agent-serving / contention systems (all 2025–2026, already cited or now added).**
- **HiveMind (2604.17111)**, **AgentRM (2603.13110)**, **CONCUR (2601.22705)** — OS/congestion
  metaphors; reactive admission (AIMD / MLFQ / congestion window). *No capacity identification by
  probing; no placement; single (or no) heterogeneous-backend metering.* Already positioned in the
  paper.
- **arXiv:2603.18897 — PASTE (MSR, Mar 2026)** — tool-aware agent serving: predicts tool
  invocations, executes them *speculatively* while the LLM generates, and co-schedules tool
  execution with returning LLM sessions. **Explicitly states tool-side congestion is invisible to
  serving systems** — *supports our problem framing*. Its levers are speculation + co-scheduling
  (latency hiding), not SLO-driven admission/QoS on bounded backends; no capacity ID. (Listed as
  "PASTE" in `docs/14`; now confirmed + expanded.)
- **arXiv:2604.06970 — "Scheduling the Unschedulable"** (Apr 2026). Client-side scheduling against
  a **black-box LLM API**: allocation (adaptive DRR), ordering (feasible-set scoring), overload
  control (admit/defer/reject on a cost ladder), exploiting *token-count priors* (semi-clairvoyant).
  **Closest system on "control an opaque backend without internals"** — but: the resource is the
  LLM API, it uses token priors not active probing, and there is no placement across heterogeneous
  backends. Must be cited.
- **arXiv:2606.11440 — INFRAMIND** (Jun 2026). Infrastructure-*aware* multi-agent orchestration:
  reads queue depths / KV pressure / latencies to drive planning, per-step routing, and scheduling.
  Inference layer (model selection, GPU scheduling); reactive to observed signals, **no probing, no
  backend-capacity identification, not MCP tool layer**.
- **arXiv:2605.08267 — Execution Envelopes** (May 2026). A *normalized admission object/contract*
  at the backend (logging, governance, resource accounting, policy hooks). "Intentionally narrow …
  does not … perform scheduling." Data-plane contract, not a controller.
- **FairBatching (2510.14392)** — nearest on *capacity estimation*, but the resource is the
  accelerator batch (inference layer). Already positioned in the paper.
- **HexAGenT (2605.16637)**, **Maestro (2606.12950)**, **SwarmX (2606.21401)**, **SAGA (2605.00528)**,
  **MORI (2606.00866)** — agentic workload scheduling at the GPU/cluster/KV layer. Different
  resource (accelerator/GPU), different mechanism (workflow-aware scheduling, speculative
  execution, KV offload). Not the bounded tool-backend layer.
- **SLOs-Serve (2504.08784)** — multi-SLO serving w/ admission, incl. a Tool-LLM scenario. Resource
  is the inference accelerator.

**C. Classical foundation (the honest "not novel" layer).**
- **Aequitas (SIGCOMM 2022)** — WFQ-based admission for RPC SLOs. "WFQ + admission → SLO" is a known
  building block.
- **Probe-based admission control is classical**: RSVP (RFC 2205/2212), measurement-based admission
  control (MBAC), DiffServ/IntServ probing. **Active probing to discover available capacity is a
  networking trope — never claim it as new.**
- **US20080301696A1 (2008, black-box external workload control)** — builds a two-resource black-box
  model from external perf monitors, estimates the saturation-avoiding workload, applies per-class
  flow control. **Closest prior art on the estimation axis** (see §8, §10).
- **Self-tuning admission / elasticity** (Yaksha `kamra2004yaksha`, autoscaling surveys) — regulate
  a knob against a measured SLO; add capacity / shed load. Our backend is fixed + external.
- **EWMA / change-point (z-score) detection** — standard control theory. Never claim as novel.

**D. Gateways & products (Levels 3–4)** — see §4.

## 4. GitHub sweep (Level 3)

Searched for MCP gateways/proxies, agent admission control, "mcp scheduler". Representative hits:

| Repo / project | What it does | Gap vs our claim |
|---|---|---|
| `microsoft/mcp-gateway` | Reverse proxy: session-aware routing, lifecycle mgmt in K8s | No QoS/scheduling/admission-for-concurrency. |
| `smart-mcp-proxy/mcpproxy-go` | Tool federation + security quarantine; token/limit bypass | Security/tool-count focus; static limits. |
| `okirmio-create/mcp-rate-limiter` | Token-bucket rate limiting proxy for MCP | Static per-call rate limit. |
| `sparfenyuk/mcp-proxy`, `supercorp-ai/supergateway` | Transport bridging (stdio↔HTTP/SSE) | Protocol, not control. |
| `metatool-ai/metamcp`, `mcprouter`, `samanhappy/mcphub`, `ravitemer/mcp-hub`, `mcpjungle/MCPJungle`, `archestra-ai/archestra`, `AmoyLab/Unla` | Aggregation/routing/registry/governance | Routing + access control, no backend-concurrency QoS. |
| `envoyproxy/ai-gateway` (MCPRoute), Kong `ai-mcp-proxy`, Solo `agentgateway` | Gateway rate limit / circuit breaker / tool filter / auth (MCP-aware) | Static config or *reactive* circuit breaking; payload-agnostic limiters; no capacity ID, no placement. |
| `ychampion` gist (Feb 2026) | "Rate limits that don't suck" design patterns (per-user/tool/integration budgets) | A blog pattern list; static budgets; **but validates per-tool/per-backend semantic limiting** — cite as practice evidence, not prior system. |
| `modelcontextprotocol/*` SDKs | Official protocol SDKs | No QoS. |

**Verdict:** the OSS gateway space is dense (routing, translation, auth, static limits, reactive
circuit breakers) but **empty of online capacity identification or SLO-driven placement**.

## 5. Products sweep (Level 4)

| Product | MCP QoS posture | Gap |
|---|---|---|
| Cloudflare AI Gateway | Edge proxy: caching, retries, rate limiting, analytics | Static limits; no backend-concurrency metering. |
| Kong AI Gateway (`ai-mcp-proxy`) | Gateway/route-level limits; per-tool limits via CEL descriptors; circuit breaker | Static; per-tool is semantic-*ish* but budget-typed, not tier/effect; no capacity ID. |
| Envoy AI Gateway (MCPRoute) | Tool filtering, auth, LB, rate limit, circuit breaking, observability | Reactive circuit breaker (Hystrix-like); payload-opaque to tier semantics; static caps. |
| Microsoft MCP Gateway | K8s reverse proxy, session routing, lifecycle | No QoS. |
| Solo agentgateway (LF) | OPA policy, rate limiting, MCP auth | Policy/security, static limits. |
| LiteLLM / Portkey / Bifrost / ContextForge | LLM routing / fallback / caching | LLM-call layer, not tool backend. |
| Smithery (registry+gateway) | Per-server auth, audit, rate-limiting controls | Quotas for cost/security, not concurrency QoS. |
| Anthropic / OpenAI / LangChain | MCP clients + connectors (auth, approval flows, tool filtering) | No server-side scheduling of shared backends. |

**Verdict:** every product enforces *static* quotas or *reactive* circuit breaking. None identifies
a backend's concurrency by probing, and none re-places enforcement across heterogeneous MCP
backends against an SLO objective.

## 6. Citation graph (Level 5)

Forward citations pulled from the Semantic Scholar Graph API (2026-08-08; metadata calls were
rate-limited, citation lists returned).

- **HiveMind (2604.17111)** → cited by: Safe Bilevel Delegation (runtime delegation safety), agent-OS
  surveys. (Partial list — API rate-limited.)
- **AgentRM (2603.13110)** (7 citations) → cited by: "Towards an Agent OS", "Architecting the
  Agentic AI Systems Stack", "ResearchLoop (evidence-gated control plane)", DelAC, Safe Bilevel
  Delegation, "Agentic Services Computing". All agent-OS / orchestration layer.
- **CONCUR (2601.22705)** → cited by: WAR (agentic RL rollouts), "Strategic Demand and Congestion
  Pricing", SmoothAgent, KernelFlume, "Characterization of Multi-Model Agentic AI Systems via
  Trace-Driven Simulation", "Efficient Serving for Dynamic Agent Workflows", **PASTE**, DualPath.
  All inference/serving layer.
- **FairBatching (2510.14392)** → cited by: PROSERVE, Regulating Branch Parallelism, LMetric,
  StreamServe. Inference layer.
- **SLOs-Serve (2504.08784)** → cited by: QoServe, SCORPIO, PROSERVE, AdaServe, TokenFlow, TokenScale…
  The whole multi-SLO LLM-serving cluster. Inference layer.

**Verdict:** the forward-closure of the three closest agent-contention systems (HiveMind/AgentRM/
CONCUR) is entirely at the **inference or agent-orchestration layer**. **No citing work appears at
the MCP tool-backend QoS layer with capacity identification.** Backward graph: their cited
foundations are OS scheduling, congestion control, and LLM serving — none covers our combination.

## 7. Patents (Level 6)

| Patent | What it covers | Gap vs our claim |
|---|---|---|
| **US20080301696A1** (2008) — "Controlling workload of a computer system through only external monitoring" | Black-box two-resource (bottleneck + delay) model fit from external perf monitors; estimates workload capacity avoiding saturation; per-class flow control | **Closest single-axis prior art.** No active sweeping/probing (fits from history), no WFQ/placement, no MCP tool semantics, no re-identification under shift. Must be addressed explicitly in the paper's related work (adds credibility, pre-empts a reviewer finding it). |
| US9860190 / US20150052250A1 | Adaptive cloud VM admission (2015) | VM placement, not call admission; no probing. |
| CN113590358A | RPA service concurrency control | RPA task pool; not MCP/agents. |
| Avaya US 8,665,714 + RSVP/MBAC family | Call admission with probing/measurement for QoS | **Confirms "probe → admit" is classical** (networking). Our delta is the *layer* (MCP tool backends), the *mechanism* (admission-cap sweep that is itself the enforcement actuator), and *re-identification under runtime shift*. |
| CAC / cellular admission patents | Capacity estimation for admission | Same scope caveat as above. |

**Verdict:** no patent covers *MCP-layer, payload-semantic, online-capacity-identification with
cross-backend QoS placement*. But the *probing-to-find-capacity* idea has deep classical roots —
**the report's headline honesty rule: never claim probing itself as novel.**

## 8. Why we're different — top-10 closest, one-line delta (Level 8)

| # | System | One-line delta (what we add that it lacks) |
|---|---|---|
| 1 | **HiveMind** (2604.17111) | Reactive AIMD vs our **probe-identified cap**; payload-opaque vs our tier/backend/effect classification; single API vs heterogeneous backends. |
| 2 | **PASTE** (MSR, 2603.18897) | Hides tool latency via speculation/co-scheduling; **no admission, no capacity ID, no SLO book** — we protect tiers under contention rather than hiding time. |
| 3 | **Scheduling-the-Unschedulable** (2604.06970) | Same opaque-backend stance, but resource = LLM API, priors = token counts; **no active probing, no placement, no MCP semantics**. |
| 4 | **INFRAMIND** (2606.11440) | Infra-aware routing/scheduling at the **inference layer**; reactive to observed queues; **no probing, no backend-capacity identity, not MCP tool layer**. |
| 5 | **SpecBox** (2607.23933) | Latency hiding via prewarm/prefetch/cache; no scheduling-by-SLO, no admission, no capacity ID. |
| 6 | **Scalable LLM Agent Tool Access** (2607.15593) | MCP gateway for routing/compat/access; **no QoS on bounded backends at all**. |
| 7 | **FairBatching** (2510.14392) | Estimates capacity at the **accelerator batch**; ours is an external bounded backend whose concurrency must be *discovered* and *placed*. |
| 8 | **Adaptive concurrency limiters** (Envoy/Hystrix/reactive AIMD) | Reacts after congestion forms, payload-agnostic, one knob; our RQ4/RQ8 baseline — **measured**: it clears mismatch but settles at a higher, noisier tail than probe-based ID. |
| 9 | **US20080301696A1** (2008) | Fits capacity from *history*; **no active sweep, no WFQ/placement, no MCP layer, no shift re-identification**. |
| 10 | **Aequitas / classical admission + MBAC/RSVP** | Known building blocks (WFQ→SLO; probe→admit). We combine them at the MCP layer with online re-identification; **we claim the combination, never the blocks**. |

## 9. Stress-test (Level 9)

For each claimed contribution, the adversarial question and the verified answer.

**C1 — Cross-layer QoS *placement* (decide where to enforce; adapt online).**
- *"Could Envoy/nginx/service-mesh do this?"* No. They are connection/request-metadata layers,
  payload-opaque; their concurrency limiter is a single reactive knob with no notion of *where* the
  queue forms (proxy vs backend-internal). Placement requires observing the migration of the queue
  inside a backend — our `X(cap)` identification + E13 ablation (opaque limiter ≈ WFQ+admission at
  the same cap; WFQ alone fails) is the evidence.
- *"Could INFRAMIND do this?"* It places *model selection / routing*, at the GPU layer, reactively.
  It does not place *enforcement caps* on external bounded backends and does not identify their
  concurrency.

**C2 — Online capacity *identification by active probing*.**
- *"Is probing novel?"* **No — reject that claim.** RSVP/MBAC (1990s) and the 2008 black-box patent
  probe/measure for capacity. The *defensible* delta: (a) applied at the MCP tool-backend layer to
  *opaque external* resources; (b) the probe **is** the enforcement actuator (an admission-cap sweep
  — no special probe traffic, the exploration is itself the policy); (c) SLO-driven **re-
  identification under runtime capacity shift** (E9); (d) combined with placement across
  heterogeneous backends. Evidence: E7 mismatch (natural fixed cap fails, QPC discovers),
  E9 shift, E12/E15 blind ID on a real server/API (settles conservatively at c=8 vs real knee ~10).
- *"Could a reactive limiter identify capacity?"* No — it converges to *a* working limit from a
  latency gradient; it does not recover the capacity *quantity*, cannot predict the migration knee
  (`N* = c(1+Z/S)`), and reacts post-hoc. Measured gap in E7/E8/E15 (adaptive settles higher +
  noisier; QPC holds SLO).

**C3 — Payload-semantic classification (tier/backend/effect).**
- *"Could any middleware parse JSON-RPC?"* Mechanically yes — reject "we invented parsing." The
  delta is *what the classification buys*: tiered WFQ + per-backend concurrency metering + effect-
  typed dedup at the MCP layer, which opaque proxies (Envoy/Kong AI Gateway is *per-tool budget*,
  not *per-tier WFQ + per-backend cap*) cannot express. Kong's CEL per-tool limits are the closest
  product capability and should be cited so the claim is precise.

**C4 — Online estimator + adaptation under shift.**
- *"Is EWMA/z-score novelty?"* **No.** Standard control theory. The delta is the *closed loop*:
  change-point → **re-identification probe** (not just re-tuning a static limit) → re-placement,
  with warm-start persistence. Reject any "novel estimator" claim.

**C5 — Calibrated queueing model + digital twin.**
- *"Is MVA / discrete-event simulation novel?"* **No.** Textbook. We claim only the *artifact*: a
  twin calibrated to the physical testbed (G5: MAPE 5.5%) used for scale sweeps, and the MVA as a
  fast in-loop predictor. Reject "we built a general-purpose simulator."

**Cross-cutting:** *"Is there anything that does all of C1–C5 at the MCP layer?"* — After the full
sweep, **no.** The three nearest systems each do one adjacent thing (react, hide, route), never
identify-and-place at the tool backend.

## 10. Rejected claims registry (Level 8/9 output)

We explicitly **do NOT claim**:
1. First to probe/measure capacity (classical: RSVP, MBAC, 2008 patent).
2. First QoS for MCP (space is active — gateways/limiters exist).
3. Novelty of WFQ/SFQ, token buckets, admission control, priority queuing (Aequitas, HiveMind).
4. Novelty of MVA / queueing networks / discrete-event simulation / digital-twins-as-a-concept.
5. Novelty of EWMA / change-point / feedback-control loops.
6. "QPC beats every static config" (honest E7: static c=4 passes both regimes; the claim is
   *adaptation without foreknowledge*, and the natural fixed choice fails in mismatch).
7. A general-purpose capacity estimator (`estimator.capacity_est` is a diagnostic; the *actuated
   settled cap* is the claim — E12 records this split explicitly).
8. Semantic elision as a contribution of this paper (deferred to Paper 2, `docs/14`).

## 11. Domain experts (Level 7)

Pending. Venue targets: **TSC, Middleware, ICDCS**. Recommended 2–3 named reviewers to consult for
"who did this first": the HiveMind authors (closest system), the MSR PASTE team, and a
systems-scheduling researcher (Aequitas/Yaksha lineage). Record names + verdicts here when run.

## 12. Red-team (Level 10) — hostile verdict (2026-08-08)

**Method.** Four independent adversarial reviewers attacked the delta from separate directions
— classical systems (probe/measure literature), adaptive-concurrency systems (deployed limiters),
modern agent/MCP systems, and products/patents/GitHub. All used primary sources only. The claim
under attack had five components: **(1)** MCP/tool-serving gateway; **(2)** opaque bounded backend;
**(3)** active probing that identifies effective backend concurrency; **(4)** online re-identification
after a capacity shift; **(5)** SLO-driven placement of WFQ weights + per-backend admission caps
across heterogeneous backends. Severity scale: **INVALIDATES** / HIGH / MED / LOW.

### 12.1 What each reviewer turned up

**Classical.** MBAC/EAC admission control (Breslau et al., SIGCOMM 2000: "hosts probe the
network … admits the flow only if the detected level of congestion is sufficiently low") and Jamin
(SIGCOMM 1995) are **per-flow, binary admit/deny, once-only**: a probe at setup decides a single
flow, produces no continuous capacity estimate, and never re-identifies. The 2008 patent
(US20080301696A1) reads as a **historical-fit black-box capacity model, not an active sweep**. No
classical work does *sweep admission cap → find knee → re-identify on shift*. Textbooks
(extremum-seeking, relay feedback, self-tuning regulators) are substrate, not prior art for the
combination.

**Adaptive concurrency.** Netflix `concurrency-limits` (2018-03-23) — VegasLimit / Gradient2Limit /
AIMDLimit, "queue_use = limit − BWE × RTTnoLoad" — is a **reactive latency-gradient limiter**: it
converges a *limit* while load persists, never recovers a capacity *quantity*, has no WFQ, no
tiers, no placement, no re-identification. Envoy adaptive concurrency (2019; docs v1.40, Gradient
controller) is closer but still a convergence controller; its docs say "minRTT is periodically
measured by only allowing a very low outstanding request count" — a controlled perturbation that is
the **closest deployed analogue to probing**, but it yields a single proxy-local limit for one
backend, has no payload semantics, no placement, and no re-identification after a backend-internal
capacity change.

**Modern agent/MCP systems.** **HiveMind** (arXiv:2604.17111) is the nearest *system* and is the
single most important non-finding: §6 **explicitly rejects probing** — "we do not implement slow
start (APIs have known baseline concurrency) or fast recovery (the concurrency space is too small
for multiplicative probing)." Its AIMD is reactive, concurrency comes from static provider profiles
(Table 4), and its circuit-breaker "half-open probe" is liveness-only. Also read and rejected as
non-invalidating: Scheduling-the-Unschedulable (2604.06970), INFRAMIND (2606.11440), SpecBox
(2607.23933), PASTE (2603.18897), AgentRM, CONCUR, Maestro, SwarmX, SAGA, Execution Envelopes
(2605.08267). Summary: **no existing system performs the full combination; the closest one
explicitly refuses the probing component.**

**Products / patents / GitHub.** Envoy's `envoy.filters.http.mcp` and MCP Router filters exist
"actively under development", and Envoy AI Gateway MCPRoute 0.5/0.7 exposes CEL access to
`request.mcp.method / backend / tool / params` — a **real composability threat** (a same-gateway MCP
filter + adaptive concurrency *could* be chained), though nothing ships them as a unitary
probe-and-place QoS feature. Patents: Google EP4036729B1 (admission control for shared services),
IBM US8869148B2 (concurrency identification), Alcatel-Lucent US7792025 (probe-based capacity
discovery **plus recalibration**). **Patents cover every individual pillar.** A 2026-04-05 blog
(nicolas-richard.github.io) assembles WFQ + SLO-driven AIMD at a gateway but adds no capacity
identification. Microsoft `mcp-gateway` and Kong `ai-mcp-proxy` do per-tool rate limits / routing
only; HAProxy `fullconn/minconn/maxconn` is static sizing.

### 12.2 Nearest threats, rated

| System | Exact overlap | Claim affected | Severity |
|---|---|---|---|
| US20080301696A1 (2008) | Black-box backend capacity from observed behaviour | (3) identification *mechanism* | **HIGH as the strongest single-axis attack — fully pre-empted** (§13, §9 C4) |
| Envoy MCP filter + adaptive concurrency (composable) | Semantic MCP parsing + a limit controller in one gateway | (1)(3)(5) combination | **MED** — composable from shipped parts, not shipped as one feature; cite it |
| US7792025 (Alcatel-Lucent) | Probe-based capacity discovery + recalibration | (3)(4) | **MED** — per-pillar patent; no placement, no MCP layer |
| EP4036729B1 (Google), US8869148B2 (IBM) | Admission control / concurrency identification | (3) | **MED** — per-pillar patents; cite as "individual pillars" |
| Envoy adaptive concurrency (Gradient) | Controlled low-rate perturbation to read a no-load signal | (3) mechanism | **MED** — convergence of a limit ≠ identification of capacity; must be distinguished |
| Netflix `concurrency-limits` | Reactive concurrency-limit adaptation to an unknown backend | (3) spirit | **LOW** — reactive; no quantity, no tiers, no placement |
| HiveMind | Nearest *system* (prioritised scheduling at agent-gateway layer) | (5) placement | **LOW** — explicitly rejects probing; reactive AIMD; static profiles |
| MBAC / Jamin (SIGCOMM 1995/2000) | Probing to gate admission | (3) | **LOW** — per-flow once-only; substrate |
| nicolas-richard.github.io (2026-04-05) | WFQ + SLO-driven AIMD at a gateway | (5) | **LOW** — no identification, no re-identification |
| Kong `ai-mcp-proxy`, Microsoft `mcp-gateway`, HAProxy `fullconn` | Per-tool limits / routing / static sizing | (5) | **LOW** |

### 12.3 Verdict

**No invalidating hit.** No paper, patent, or shipped system does all five components together:
probe → identify effective concurrency → re-identify under shift → SLO-place WFQ weights + per-backend
caps at the MCP tool-serving layer. The two genuinely uncomfortable findings are **(a)** the 2008
patent as the closest single-axis prior art on black-box capacity (already pre-empted in §9 C4 / §13),
and **(b)** the Envoy MCP-filter + adaptive-concurrency **composability** — the strongest honest
attack, because it re-frames the claim from "first possible combination" to "first shipped as a
unitary system at the MCP layer." The red-team trims three overreaches:

1. **Probing is classical.** Kill any residual "first to probe" phrasing; the defence is the
   *knee-sweep that is itself the actuator* + re-identification, not probing per se.
2. **A reactive limiter is not an identifier.** Netflix/Envoy converge a *limit* that evaporates
   when load drops; the sweep recovers a *capacity* that persists. The paper must say this
   distinction out loud, or a reviewer will conflate them.
3. **HiveMind is the decoy.** Nearest system, zero overlap on the hard part — it *refuses* probing
   in writing. Cite that sentence; it is the strongest evidence the combination was not prior work.

### 12.4 Required before submission

1. Cite: US20080301696A1, US7792025, EP4036729B1, US8869148B2, Netflix `concurrency-limits`, Envoy
   adaptive concurrency, Envoy `envoy.filters.http.mcp` + AI Gateway MCPRoute, MBAC (Breslau 2000),
   Jamin 1995, the nicolas-richard.github.io assemblage.
2. Add the reactive-limit-vs-identified-capacity distinction (§12.3.2) to Related Work.
3. Add the composable-but-not-shipped sentence about Envoy (§12.3(b)).
4. Keep the HiveMind "refuses probing" quote in Related Work.

## 13. Defended novelty statement (one paragraph)

MCP-QoS is, to the best of the 2026-08-08 audit (see §12 for the hostile red-team), the first system
to **ship as a unitary controller** that treats a **bounded, opaque MCP tool backend as a schedulable
resource whose effective concurrency is unknown** and to
govern it with a **controller that identifies that concurrency by active probing** (an admission-cap
sweep that is itself the enforcement actuator) and **re-places WFQ weights and per-backend admission
caps online** against a weighted SLO-attainment objective — validated on real MCP servers (E11,
E12), under runtime capacity shift (E9), and with a calibrated digital twin (G5). The individual
building blocks (WFQ, admission control, probing, queueing models, feedback control) are classical
and are claimed only as substrate; the contribution is their *combination at the tool-serving layer
with online identification and placement*, and the honest E7/E9 evidence that a natural static
placement fails where identification succeeds.

## 14. Actions before submission

1. **Re-run** `scripts/arxiv_sweep.py` (and the web/product sweeps) within 2 weeks of submission;
   append results to this chapter.
2. **Add to paper Related Work (flagging, not doing):** (a) PASTE (2603.18897), INFRAMIND
   (2606.11440), Scheduling-the-Unschedulable (2604.06970), SpecBox (2607.23933), the cloud-scale
   MCP gateway (2607.15593), Execution Envelopes (2605.08267); (b) a sentence that *probe-based
   capacity discovery is classical* (RSVP/MBAC, Jamin 1995, Breslau 2000) and cite the 2008
   black-box patent (US20080301696A1) as the closest single-axis prior art — this pre-empts the
   strongest attack; (c) Kong/Envoy per-tool rate limits as the closest product capability;
   (d) the §12 red-team list — Netflix `concurrency-limits`, Envoy adaptive concurrency,
   US7792025/EP4036729B1/US8869148B2, Envoy `envoy.filters.http.mcp` + AI Gateway MCPRoute, and
   the HiveMind "refuses probing" quote — plus the reactive-limit-vs-identified-capacity
   distinction and the composable-but-not-shipped sentence.
3. **Optionally extend `tab:related`** (paper §7.4) with the new rows (PASTE, INFRAMIND, S-t-U).
4. **HiveMind head-to-head** remains the most valuable experiment to add (already scoped in
   `docs/14`).
5. Record domain-expert consultations (§11). (Red-team run **done 2026-08-08**, §12 — hostile
   verdict: no invalidating hit; three overreaches trimmed, five citations required.)

## 15. Addendum (2026-10-28): database MPL-tuning literature

Added for the E16 pre-registration ([21](21-model-based-tier-aware-identification-pilot.md) §11, §14).
**Depth of reading, stated honestly:** the ICDE 2006 paper was read through its abstract, introduction,
organisation and the controller section (§4.3). The two VLDB papers are scanned PDFs read from an OCR text
layer: for each I read the abstract, introduction, related-work section, the description of the control
mechanism, and the conclusion/summary. I did **not** read their experimental sections or appendices line by
line, and OCR errors (garbled names and symbols) mean a few citation keys below are uncertain. A full read
of all three papers remains advisable before submission.

| Paper | What it does | Relevance to MCP-QoS |
|---|---|---|
| Schroeder, Harchol-Balter, Iyengar, Nahum, Wierman, *How to determine a good multi-programming level for external scheduling*, ICDE 2006 | Studies external scheduling: a limit on the number of transactions inside the DBMS (the MPL) with the rest held in an external queue the application can order. Asks **how low an MPL can be chosen without hurting throughput**. Develops a feedback controller augmented by queueing-theoretic models that supplies good starting values; reports convergence in under 10 iterations; targets the minimum MPL that limits throughput loss to 5%. Shows external prioritisation of transactions can be nearly as effective as internal prioritisation when the MPL is set appropriately. | **Closest ancestor of the whole external-queue-plus-cap idea and of E16's H1.** "Find the lowest cap with near-optimal throughput, using feedback plus a queueing model, in front of an opaque backend, with prioritisation in the external queue" is already in this paper. It also contains a citable operational definition of the knee (minimum MPL within 5% throughput loss). |
| Moenkeberg & Weikum, *Performance evaluation of an adaptive and robust load control method for the avoidance of data-contention thrashing*, VLDB 1992 | Self-tuning load control: monitors a data-contention metric (the conflict ratio, with a workload-independent critical value of 1.3) and suspends admission of new transactions or cancels blocked ones when it is exceeded. Its comparison table also describes a **throughput-feedback method** from earlier work (cited in the OCR text as [HW91], apparently Heiss & Wagner; verify): it measures throughput over fixed intervals and raises the degree of multiprogramming when throughput rose and lowers it when it fell, with the step sized from the gradient of the observed throughput curve. The paper notes this method's sensitivity to the choice of measurement interval. | Precedent for adaptive concurrency limiting without manual tuning, and — through the throughput-feedback method it cites — for **throughput-gradient tracking of the knee**, which is the nearest ancestor of a reactive throughput-based baseline. Different signal for the paper's own method (lock conflicts); no tiers. |
| Brown, Mehta, Carey, Livny, *Towards automated performance tuning for complex workloads*, VLDB 1994 | "M&M": a feedback-based algorithm that sets the MPL and memory allocation for each workload class independently to meet per-class response-time goals. Per-class control intervals are defined by a number of completions (a balance between statistical significance and responsiveness), decisions use exponentially weighted averages, MPL is adjusted by heuristics, non-integral MPL limits and MPL reductions are supported, and an admission delay is used. Evaluated by simulation: response times within a few percent of goals for mixed workloads, with one goal set violated by more than 5%. Its related-work section says very few goal-oriented resource managers existed and names IBM MVS's resource manager as a commercial example. | Precedent for **per-class, goal-driven adaptive MPL with feedback and smoothing**. This weakens any claim that class- or SLO-aware adaptive concurrency control is new in itself. |

**Consequences for the paper's claims**
1. Do not describe finding "the lowest cap that preserves throughput" as new. State that the MCP-QoS
   formulation follows the ICDE 2006 line and differs by (a) the MCP tool-call boundary and
   payload-derived tiers, (b) the specific probe and re-probe-after-shift procedure, (c) agent-traffic
   evaluation including capacity shifts and interactive-tail protection.
2. Cite all three papers in the manuscript's related work (the ICDE 2006 entry exists; add the two VLDB
   papers) and correct the ICDE 2006 author list in `refs.bib` (five authors, including Wierman).
3. The ICDE controller is a natural **additional baseline** for E16: a feedback controller that targets
   the minimum cap within 5% of peak throughput. It is not in the frozen E16 protocol; adding it would
   require a numbered, dated amendment to `docs/21` before any E16 data is collected.
4. The 1992 paper's throughput-feedback method (hill-climb on the throughput gradient) is a second missing
   reactive baseline, and a closer one to the "throughput knee" framing than the latency-gradient limiters
   (Gradient2, AIMD) now in E16. Whether to add it is the author's decision (see `docs/21b`).
5. The honest positioning is therefore: online, feedback-driven, class-aware concurrency limiting in front of
   an opaque shared resource has a 30-year database lineage. What E16 can still contribute is evidence, in the
   MCP tool-serving setting, about how a *model-fit-plus-uncertainty* identifier compares with bisection and
   with reactive controllers, and what tier-protected probing costs.
