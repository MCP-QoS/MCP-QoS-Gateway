# 14 — Related Work & Novelty Positioning

This chapter is the **scoop-check** and the honest positioning of the contribution against the
2025–2026 literature. The agent-serving / agent-QoS space filled up fast; novelty here is a
**precise delta**, not the broad topic. Re-run this sweep right before submission — the field
moves monthly.

## The neighbourhood (what already exists)

**Concurrent LLM agents on shared / rate-limited backends — the nearest neighbours.**
- **HiveMind** (arXiv:2604.17111, 2026) — a *transparent proxy* for concurrent LLM agents on a
  shared rate-limited API: admission control + rate-limit tracking + AIMD backpressure + circuit
  breaking + token budgets + **priority queuing**, <3 ms overhead, open-source. **This is the
  closest system** and the primary baseline to beat; our implementation plan already names it.
- **AgentRM** (arXiv:2603.13110, 2026) — OS-inspired resource manager, transparent proxy,
  declarative policies.
- **CONCUR** (arXiv:2601.22705, 2026) — frames agent admission control as TCP congestion control
  (KV cache = bandwidth).
- **DAG-Aware Request Scheduling for LLM Agent Workloads Under External Rate Limits** (Stanford
  cs244c) — scheduling agents under rate-limited backends.

**SLO-aware serving (overlaps the objective/admission ideas, but at the inference/GPU layer).**
- **SLOs-Serve** (arXiv:2504.08784) — multi-SLO serving *with admission control* and an explicit
  **Tool-LLM** scenario.
- **HexAGenT** (arXiv:2605.16637) — workflow-aware **SLO-risk** scheduling.
- **FairBatching** (arXiv:2510.14392) — per-backend admission budgets + online capacity estimation.
- **PASTE / Continuum / CacheTTL** — tool-call latency hiding, KV-cache TTL management.

**Classical foundation.**
- **Aequitas** (SIGCOMM 2022) — WFQ-based admission control for RPC-level SLOs in datacenters.
  This means **"WFQ + admission → SLO" is a known building block**, not a contribution.

**MCP-specific.** MCP QoS appears conceptually in surveys (adaptive transport, arXiv:2508.19239)
and context-sharing work (arXiv:2601.11595); no system was found doing SLO-driven QoS *control*
at the MCP tool-backend layer with online capacity identification + a validated twin.

## What is NOT claimed as novel

- **WFQ / SFQ scheduling** (Parekh–Gallager; Aequitas). Building block.
- **Token-bucket rate policing.** Classic.
- **Admission control / priority queuing for agent contention** — HiveMind, AgentRM, CONCUR.
- **Load-dependent MVA** for closed networks (Reiser–Lavenberg). Textbook.
- **"First QoS for MCP"** — do not claim this; the space is active.

## The defensible novelty (the precise delta)

The contribution is a **combination** unclaimed at the MCP tool-serving layer:

1. **Cross-layer QoS *placement*** — deciding *where* enforcement lives (proxy vs backend-internal
   queue) and adapting it. No "where should QoS live" framing was found.
2. **Online backend-capacity *identification* by active probing** — sweeping the admission cap to
   discover an *opaque* backend's real concurrency/knee. The neighbours are **reactive**
   (AIMD/congestion signals) or estimate GPU capacity; identifying an external backend's
   concurrency by probing is the strongest differentiator.
3. **Multiple heterogeneous backends** with per-backend caps (Postgres pool + rate-limited API +
   filesystem) — vs HiveMind's single rate-limited API.
4. **Calibrated queueing model + discrete-event digital twin** for the contention-migration knee
   and scale sweeps.
5. **Runtime adaptation under capacity shift** (E9) — re-identifying when the backend changes mid-run.

**One-sentence claim that survives review:**
> *A cross-layer QoS **placement** controller that **identifies each MCP backend's real concurrency
> online (active probing)** and re-places WFQ weights + per-backend admission caps to hold
> interactive SLOs under multi-agent load — validated with a calibrated queueing model + digital
> twin, and robust to runtime capacity shift.*

## Positioning requirements for the paper

- A **Related Work** section with a one-line delta per system above (missing HiveMind especially
  would be an easy desk-reject).
- A **direct empirical comparison vs HiveMind** as a baseline (already planned as the API-layer
  comparator) — this converts the nearest scoop risk into a result.
- Treat HiveMind/AgentRM/CONCUR as **concurrent work** (all ~2026); scope "first/novel" claims to
  the specific combination above.

**External validity on HiveMind's turf — done (E11).** MCP-QoS now runs in front of *real*
off-the-shelf MCP servers (the official filesystem + postgres servers, via a stdio↔HTTP bridge)
hitting a real Postgres, and cuts interactive p99 **~7× (605→84 ms, 22.7%→100% SLO; single runs, see [07](07-experiments-and-gates.md))** — with QPC
matching it online (no hand-tuning). This is the real-MCP-infrastructure evidence reviewers will
expect given HiveMind's real-world grounding. See [07 — Experiments](07-experiments-and-gates.md#e11--real-mcp-servers-external-validity).
Honest gap that remains: real agent *frameworks* (Claude Code / OpenAI Agents) — deferred as a
supplementary demo (no keys; live agents aren't reproducible for a measured p99 table).

## Semantic elision — deferred (future work / Paper 2)

MCP payloads carry effect/idempotency semantics a byte-level proxy cannot see, enabling a third
QoS lever beyond schedule/admit: **elide** — coalesce/cache safe idempotent reads, shape writes.
This is promising but **not** the headline of this paper: request coalescing/caching is decades
old (CDNs, thundering-herd, RPC collapsing), so the novelty would have to be *effect-typed,
controller-integrated, SLO-optimizing elision*, which is a second contribution and a full
reframing. **Decision:** keep the core paper on placement + capacity identification + twin +
shift; include semantic elision only as an **optional ablation** (`WFQ → +Admission → +Elision`
on duplicate-heavy workloads) *if* results are compelling, and otherwise carry it as
**Paper 2 — "Semantic QoS for MCP Tool Serving."** Do not move the goalposts of the current paper.
