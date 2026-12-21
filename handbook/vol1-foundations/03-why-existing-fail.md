# Chapter 3 — Why Existing Systems Fall Short

> *The building blocks all exist. What's missing is a controller that decides **where** to
> enforce QoS and **discovers** the capacity it's enforcing against.*

It would be dishonest to claim nobody has scheduled a queue before. Weighted fair queuing,
admission control, priority queues, closed-network queueing theory — all decades old. This
chapter surveys the families of prior art, says plainly what each contributes and why each is
*insufficient on its own* for the Chapter 2 problem, and lands on the **precise delta** that
is defensible as novel. Breadth here is table-driven; depth is reserved for the two ideas that
actually differentiate the work.

---

## 3.1 Opaque proxies: right place, no eyes

Envoy, nginx, HAProxy, Istio sit exactly where MCP-QoS sits — on the wire between callers and
servers — and they are excellent at L4/L7 traffic management: TLS, retries, circuit breaking,
round-robin/least-request load balancing, rate limiting by header or path.

Why they don't solve it: they are **payload-opaque** to MCP semantics. To Envoy, every
`POST /mcp` is an identical opaque body. It cannot tell an interactive `file_read` from a
background `slow_api`, because the discriminator lives *inside* the JSON-RPC payload
(`params.name`) and in an out-of-band tier signal — not in a routable URL or a standard header
it models. You can bolt on a Lua/Wasm filter to parse the body, at which point you are building
MCP-QoS's classifier inside Envoy — which is the point: **the classification is the hard part,
not the proxying.** And crucially, none of these proxies *identify a backend's concurrency* or
*re-place* enforcement as it migrates; they enforce a static, operator-supplied policy.

## 3.2 The scheduling family: known algorithms, wrong question

There is a rich menu of schedulers. MCP-QoS uses one of them (WFQ/SFQ, Chapter 4). None is
novel here — the novelty is not the scheduler but the *controller that configures it*. For
reference, the menu and why each is or isn't the right base primitive:

| Scheduler | Idea | Fairness / guarantee | Why not (as the base) |
|---|---|---|---|
| **FIFO** | serve in arrival order | none | starves the important tier (Ch. 2) |
| **Strict priority** | always serve highest class first | absolute priority | starves lower tiers entirely; brittle |
| **Round-robin / DRR** | cycle classes; DRR adds byte deficits | throughput-fair | no latency weighting; coarse |
| **WFQ / SFQ** | virtual-time tags; serve smallest tag | **weighted, work-conserving, bounded delay** | *chosen* — see Ch. 4 |
| **WF2Q** | WFQ + eligibility (don't serve early) | tighter GPS approximation | added complexity we don't need at these rates |
| **EDF** | earliest deadline first | optimal for meeting deadlines | needs per-request deadlines; overload-fragile |
| **Lottery / Stride** | proportional-share via tickets | probabilistic share | weaker tail guarantees than WFQ |
| **Linux CFS** | virtual-runtime fair CPU scheduling | proportional CPU | designed for CPU threads, not RPC tiers |

The key realization: **every one of these presumes you already know where the queue is and how
much capacity sits behind it.** They schedule *a* queue. The Chapter 2 problem is that the queue
that matters *moves* (contention migration) and the capacity behind it is *unknown and changing*.
No scheduler addresses that; it is a control problem layered above the scheduler.

## 3.3 The admission-control family: reactive, not identifying

Admission and congestion control is the second half of the fix (Ch. 2). The classical menu:

| Mechanism | Idea | Signal it reacts to | Limitation for us |
|---|---|---|---|
| **Token / leaky bucket** | police rate to a fixed budget | configured rate | needs the budget *given*; static |
| **Concurrency limit** | cap in-flight requests at `L` | configured `L` | which `L`? = the unknown `c` |
| **AIMD** (TCP-style) | additive up, multiplicative down | loss / 429 / latency | oscillates; finds *a* point, doesn't *identify* `c` |
| **Vegas / BBR** | model delay/bandwidth | RTT, delivery rate | congestion-control heuristics, not capacity ID |
| **Circuit breaker** | trip open on error surge | error rate | protects, doesn't optimize placement |
| **Load shedding** | drop excess under overload | queue depth | drops work; no tier optimization |

All of these are **reactive**: they nudge a control variable in response to a congestion signal
and settle near a working point. That is genuinely useful and MCP-QoS's admission cap resembles
a concurrency limit — but the distinctive move (Ch. 7) is to **actively identify** the concurrency
`c` by *probing* (sweeping the cap and reading the throughput knee), rather than merely reacting
to backpressure. Reactive methods find *a* stable cap; they do not tell you the backend's true
`c`, and they re-converge slowly and blindly when `c` changes.

## 3.4 Cluster managers: right idea, wrong layer and granularity

Google Borg and Kubernetes do QoS-class scheduling (guaranteed / burstable / best-effort),
admission (the scheduler, quotas), and eviction. They are the spiritual ancestors of tiered
service. But they operate at the **container/pod** granularity on **CPU and memory**, over
**seconds-to-minutes** control loops. The Chapter 2 failure is at the **individual tool-call**
granularity, on a **connection-pool/rate-limit** resource, over **millisecond** dynamics. A
Kubernetes HPA cannot protect a p99 that blows out in the 200 ms it takes a background flood to
saturate a pool, and it cannot reason about *which JSON-RPC call* should go next. Different
layer, different resource, different timescale.

## 3.5 The nearest neighbours: agent-serving QoS (2025–2026)

The genuinely close work is recent and must be cited honestly — treat it as **concurrent**.

| System | What it is | Closest overlap | The delta MCP-QoS adds |
|---|---|---|---|
| **HiveMind** (2026) | transparent proxy for concurrent LLM agents on **one** rate-limited API: admission + AIMD backpressure + circuit breaking + token budgets + **priority queuing**, <3 ms | the whole shape of the proxy | *multiple heterogeneous* backends; **capacity *identification* by probing** (vs AIMD reaction); cross-layer *placement* |
| **AgentRM** (2026) | OS-inspired resource manager, transparent proxy, declarative policies | tiered policy | online capacity ID + validated twin |
| **CONCUR** (2026) | agent admission as TCP congestion control (KV-cache = bandwidth) | admission-as-congestion | targets external backend concurrency, not KV cache |
| **Aequitas** (SIGCOMM'22) | WFQ-based admission for RPC SLOs in datacenters | **"WFQ + admission → SLO" is a known block** | applied + *adapted online* at the MCP layer with unknown capacity |
| **SLOs-Serve / FairBatching / HexAGenT** (2025) | SLO-aware *inference* serving; per-backend admission budgets; online capacity estimation | objective & admission ideas | at the **GPU/inference** layer, not the MCP tool-backend layer |

**HiveMind is the system to beat**, and the honest reading is that MCP-QoS is *not* the first
to admit-and-prioritize concurrent agents. What it adds is a **precise combination** none of
them offer at the MCP tool-serving layer.

## 3.6 The precise, defensible delta

Stripping it to what survives review, the contribution is a *combination*, not a primitive:

1. **Cross-layer QoS *placement*.** Deciding *where* enforcement must live — the proxy queue
   vs. the backend-internal queue — and moving it as contention migrates. No prior system
   frames "where should QoS live" as the decision.
2. **Online backend-capacity *identification by active probing*.** Sweeping the admission cap
   downward to find an *opaque* backend's real concurrency `c` from the throughput knee — as
   opposed to reacting to congestion signals (AIMD) or estimating GPU capacity. **This is the
   strongest differentiator.**
3. **Multiple heterogeneous backends** with per-backend caps (Postgres pool + rate-limited API
   + filesystem) — versus HiveMind's single API.
4. **A calibrated queueing model + discrete-event digital twin** for the contention-migration
   knee and scale sweeps to thousands of agents.
5. **Runtime adaptation under capacity shift** (E9): re-identifying when the backend changes
   `c` mid-run.

The one-sentence claim written to survive a hostile reviewer:

> *A cross-layer QoS **placement** controller that **identifies each MCP backend's real
> concurrency online by active probing** and re-places WFQ weights + per-backend admission caps
> to hold interactive SLOs under multi-agent load — validated with a calibrated queueing model +
> digital twin, and robust to runtime capacity shift.*

⚖️ **Honest scope — what is *not* claimed.** WFQ/SFQ, token buckets, priority queuing, admission
control for agent contention, and load-dependent MVA are **building blocks**, not contributions.
"First QoS for MCP" is **not** claimed — the space is active. And, foreshadowing Chapter 10: a
*conservative* fixed cap also passes the SLO in the studied regimes, so the claim is
**adaptation without foreknowledge**, not universal dominance over static configs. Chapter 10
shows the exact regime where the *natural* fixed choice fails and QPC does not — that gap is the
evidence, and it is stated without inflation.

## 3.7 A note on semantic elision (deferred)

MCP payloads expose *effect/idempotency* semantics an opaque proxy cannot see, which enables a
third lever beyond schedule/admit: **elide** — coalesce/cache safe idempotent reads, shape
writes (the classifier already computes a dedup key for READs, Ch. 1). This is promising but
**deliberately out of scope** for the core contribution: request coalescing/caching is decades
old (CDNs, RPC collapsing), so it would need to be *effect-typed, controller-integrated,
SLO-optimizing* elision to be novel — a second paper. It is carried as an optional ablation and
"Paper 2," and the current paper's goalposts are not moved to include it.

---

## Key takeaways

- Every building block already exists; **opaque proxies** lack payload semantics, **schedulers**
  and **admission mechanisms** assume a known queue and known capacity, and **cluster managers**
  operate at the wrong layer/granularity/timescale.
- The nearest neighbours (**HiveMind**, AgentRM, CONCUR, Aequitas) are concurrent work and must
  be cited as such; MCP-QoS is *not* the first to admit-and-prioritize agents.
- The defensible novelty is a **combination**: cross-layer *placement* + **online capacity
  identification by probing** + heterogeneous backends + calibrated twin + shift-robustness.
- The strongest single differentiator is **identifying an opaque backend's concurrency by active
  probing**, versus everyone else's *reactive* congestion control.
- Framing is **adaptation without foreknowledge**, never universal dominance.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Build the classifier in the proxy, not a Wasm filter in Envoy | classification *is* the hard part; keep it first-class | Envoy + Lua (reimplements the classifier, still no capacity ID) |
| Active probing to identify `c` | reactive AIMD finds *a* point, not the true knee, and re-converges blindly | AIMD/BBR-style reaction only |
| Cite HiveMind as the baseline to beat | honesty; converts scoop risk into a result (E11) | claim "first QoS for MCP" (desk-reject risk) |
| Defer semantic elision | coalescing/caching is old; needs its own reframing | fold it in and dilute the core claim |

## References

- Parekh & Gallager, *A Generalized Processor Sharing Approach…* (WFQ, 1993–94).
- Zats et al., *Aequitas: Admission Control for Performance-Critical RPCs* (SIGCOMM 2022).
- Verma et al., *Large-scale cluster management at Google with Borg* (EuroSys 2015).
- HiveMind (arXiv:2604.17111), AgentRM (arXiv:2603.13110), CONCUR (arXiv:2601.22705),
  SLOs-Serve (arXiv:2504.08784) — see [`docs/14-related-work.md`](../../docs/14-related-work.md).

## Links to the implementation

- Related-work / novelty positioning (kept current) — [`docs/14-related-work.md`](../../docs/14-related-work.md)
- The capacity probe that embodies delta #2 — [`control/qpc_controller.py`](../../control/qpc_controller.py) (`_Probe`)
- Payload-semantic classifier (delta over opaque proxies) — [`dataplane/classifier.py`](../../dataplane/classifier.py)

---

*Next: Chapter 4 — the theory you need to reason about all of it: M/M/c and Little's law, the
closed-network MVA that yields `N*`, WFQ/SFQ virtual time, and the control loop that ties it
together.*
