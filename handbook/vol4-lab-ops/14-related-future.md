# Chapter 14 — Related Work, Limitations, and Future Directions

> *Where MCP-QoS sits in a fast-moving field, what it honestly cannot yet do, and the problems
> worth solving next. The value of a handbook is that it tells you where the edges are.*

Chapter 3 positioned the contribution against prior art at a summary level; this chapter goes
deeper on the neighbours a reviewer will name, then catalogues the limitations the project carries
*openly* and the research directions that follow directly from them. It closes the book.

---

## 14.1 Related work, in depth

The agent-serving / agent-QoS space filled up fast in 2025–2026; the neighbours must be treated as
**concurrent work**, and the honest positioning is a *precise delta*, not the broad topic. Re-run
the scoop-check before any submission — the field moves monthly
([`docs/14-related-work.md`](../../docs/14-related-work.md)).

**HiveMind (arXiv:2604.17111, 2026) — the system to beat.** A transparent proxy for concurrent LLM
agents on a *single* rate-limited API: admission control + rate-limit tracking + AIMD backpressure
+ circuit breaking + token budgets + **priority queuing**, < 3 ms overhead, open-source.
*Strengths:* production-grade, real-world grounded, low overhead. *Weaknesses vs. our setting:* one
homogeneous backend; admission is **reactive** (AIMD converges to *a* operating point via
congestion signals) rather than **identifying** the backend's concurrency. *Why not enough:* it
cannot reason about heterogeneous backends with different `c`, nor discover an opaque backend's
true concurrency by probing, nor re-identify on a capacity shift. **E11 answers HiveMind on its own
turf** (real off-the-shelf MCP servers, ~8× interactive gain).

**AgentRM (arXiv:2603.13110, 2026).** An OS-inspired resource manager: transparent proxy,
declarative policies. *Strength:* clean policy abstraction. *Gap:* no online capacity
identification, no validated twin.

**CONCUR (arXiv:2601.22705, 2026).** Frames agent admission as **TCP congestion control** (KV cache
= bandwidth). *Strength:* principled congestion framing. *Gap:* targets the *inference* resource
(KV cache), not an external backend's concurrency; congestion-reactive, not identifying.

**Aequitas (SIGCOMM 2022).** WFQ-based admission control for RPC-level SLOs in datacenters. *This is
the classical foundation* — it establishes that **"WFQ + admission → SLO" is a known building
block**, not a contribution. MCP-QoS's delta is applying it at the MCP layer *with online capacity
identification under unknown, shifting capacity*.

**SLO-aware inference serving (SLOs-Serve, FairBatching, HexAGenT, 2025).** Multi-SLO serving with
admission and *online capacity estimation* — genuinely overlapping ideas, but at the **GPU /
inference** layer, not the MCP tool-backend layer. FairBatching's per-backend admission budgets +
online capacity estimation is the closest *mechanism*; the layer and the identification-by-probing
are the distinction.

**The precise delta (recap, Chapter 3):** cross-layer QoS **placement** + **online capacity
identification by active probing** + **heterogeneous backends** + **calibrated model + twin** +
**shift-robustness**. The single strongest differentiator is **identifying an opaque backend's
concurrency by probing**, versus everyone else's *reactive* congestion control. The one-sentence
claim written to survive review is in Chapter 3, §3.6.

## 14.2 Limitations carried openly

The project's principle is to surface real limits, not bury them. In one place:

| # | Limitation | Consequence | Where discussed |
|---|---|---|---|
| L1 | **Single-class water-fill model** | can't rank counterfactual weight/cap settings on a saturated closed loop ⇒ weight search + model-driven cap search **gated off**; loses the mismatch-`J` case to a balanced static | Ch. 7, 10 |
| L2 | **Constant-`S` assumption** | model/twin over-predict in under-saturated / cache-warming regimes | Ch. 6, 8, 10 |
| L3 | **Single-proxy** | distributed WFQ / shared rate policing not built | Ch. 13 |
| L4 | **No physical k8s cluster** | scale shown only via the (validated) twin; `K` fixed to 1 | Ch. 13 |
| L5 | **No live agent framework** | E11 uses the reproducible generator issuing real tool calls, not Claude Code / OpenAI Agents (no keys; not reproducible for a p99 table) | Ch. 10, 11 |
| L6 | **No unit tests** | gates/experiments are the only tests; `tests/` absent | Ch. 13 |
| L7 | **G1 partial** | the cliff is shown; multi-implementation reproduction deferred | Ch. 9 |
| L8 | **G7 pending** | across-run CIs need 5–10 reps on the testbed (runner ready) | Ch. 11 |

None of L1–L8 undermines the surviving claim (*adaptation without foreknowledge, on real MCP
servers*). L1 and L8 are the two that most shape the paper: L1 bounds *what* is claimed (not
universal dominance), L8 is the last execution step to a thesis-grade result.

## 14.3 Future directions

Each direction follows directly from a limitation or a deferred lever.

- **The multi-class closed-network model (fixes L1).** The keystone next step. A multi-class
  load-dependent MVA would let the optimizer rank counterfactual weight splits and cap settings
  correctly on a saturated closed loop — turning on `explore_weights` and `search_caps`
  (`optimizer.solve`, both implemented and gated). This would let QPC also chase the balanced cap
  where the aggregate objective rewards it, closing the one non-dominant result.

- **Semantic elision (Paper 2).** MCP payloads expose effect/idempotency semantics a byte-level
  proxy can't see. The classifier already computes a dedup key on READs (Chapter 6); the unbuilt
  lever is **effect-typed, controller-integrated, SLO-optimizing elision** — coalesce/cache safe
  idempotent reads, shape writes. Because coalescing/caching is decades old (CDNs, RPC collapsing),
  the novelty must be the effect-typed, controller-integrated framing — a full second contribution,
  carried as *Paper 2 — "Semantic QoS for MCP Tool Serving"*. (The mechanism ablation itself is now
  built — E13, `No QoS → Opaque limiter → WFQ → +Admission` — so the remaining lever is the
  `+Elision` rung on duplicate-heavy workloads.)

- **Distributed / federated QPC (fixes L3).** Multi-proxy fairness via a shared virtual-time layer
  (Redis) and a Redis-Lua token bucket; a federated controller identifying capacity across a fleet
  of proxies fronting shared backends.

- **A learned controller.** The current QPC is a model-predictive search over a small discrete
  space. An RL / Bayesian-optimization controller could learn the placement policy directly from
  telemetry — with the caveat that identification-by-probing gives a strong, interpretable
  inductive bias the learned version should keep rather than discard.

- **Real agent frameworks (fixes L5)** and **a physical cluster (fixes L4).** Drive the proxy with
  Claude Code / OpenAI Agents as a supplementary demo, and deploy on real multi-node k8s to convert
  the twin's scale claims into measured ones.

## 14.4 Conclusion

MCP-QoS starts from a sharp, real failure — the latency cliff when many agents share a bounded
backend through the Model Context Protocol — and answers it with a control system that does the one
thing the neighbours don't: it **discovers each backend's true concurrency online by probing, and
re-places QoS to protect the interactive tail** without being told the capacity, recovering even
when that capacity is cut mid-run. The evidence chain (E1→E13) is honest about its one non-dominant
case, validated on real MCP servers, ablated mechanism-by-mechanism, and compared against an
opaque payload-agnostic limiter — which matches it given the cap, so the differentiator is the
online identification. The research core is complete through Gates G0–G6, the E13 ablation carries
across-run 95% CIs, and a full formal + figure-complete paper draft exists; what remains is broader
multi-rep CIs on E7/E9 and finalizing the write-up (G7 / P8). This handbook exists so that whoever picks
the project up next — including a future version of its author — can reconstruct not just *what* was
built, but *why every piece is the way it is*, and where the edges are.

---

## Key takeaways

- The neighbours (**HiveMind**, AgentRM, CONCUR, Aequitas, the SLO-inference systems) are
  concurrent work; the delta is a **precise combination**, and the strongest differentiator is
  **capacity identification by probing** vs. everyone's **reactive** congestion control. **E11**
  answers HiveMind on real MCP servers.
- Eight limitations are carried **openly** (L1–L8); the two that shape the paper are the
  **single-class model** (bounds the claim) and **G7 reps** (the last step to thesis-grade).
- Future work follows the limitations: the **multi-class model** (unlocks weight/cap search),
  **semantic elision** (Paper 2), **distributed QPC**, a **learned controller**, and **real
  frameworks + a physical cluster**.
- The surviving contribution is deliberately narrow and solid: **online capacity identification +
  cross-layer QoS placement at the MCP tool-serving layer, robust to capacity shift, on real
  servers.**

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Treat neighbours as concurrent work | honesty; the field is ~2026 | claim "first QoS for MCP" (desk-reject) |
| Defer semantic elision to Paper 2 | coalescing is old; needs its own reframing | dilute the core claim |
| Gate weight/cap search until the multi-class model | ranking is unreliable without it | ship an over-throttling search |
| Publish limitations in one table | reviewer credibility; maintainer clarity | scatter or omit them |

## References

- Full related-work sweep + novelty positioning: [`docs/14-related-work.md`](../../docs/14-related-work.md).
- HiveMind (2604.17111), AgentRM (2603.13110), CONCUR (2601.22705), SLOs-Serve (2504.08784),
  FairBatching (2510.14392), Aequitas (SIGCOMM 2022).
- The P0–P8 / G0–G7 plan: [`MCP-QoS_Implementation_Plan.md`](../../MCP-QoS_Implementation_Plan.md).

## Links to the implementation

- Gated multi-class levers — [`control/optimizer.py`](../../control/optimizer.py) (`explore_weights`, `search_caps`)
- Effect-typed dedup key (elision hook) — [`dataplane/classifier.py`](../../dataplane/classifier.py)
- Multi-rep runner (the G7 step) — [`experiments/repeat.py`](../../experiments/repeat.py)

---

*End of the MCP-QoS Research Handbook.*
