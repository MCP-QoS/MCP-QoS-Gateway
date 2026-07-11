<!-- FRONT MATTER -->

# MCP-QoS Research Handbook

### Design, Theory, Implementation, Evaluation, and a Complete Engineering Guide

*A systems-research handbook for a QoS control system at the Model Context Protocol
tool-serving layer.*

---

## Preface

When many AI agents share the same tools, the tools become the bottleneck — and the failure
is not gradual. It is a *cliff*: tail latency for a human-facing agent jumps by two orders of
magnitude the moment a background batch job saturates a shared database pool. MCP-QoS is a
control system that keeps the important work fast anyway, and that **discovers how much
capacity each backend really has by probing it online**, so it does not need to be told.

This handbook is the book *behind* the paper. The paper makes one argument to reviewers. The
handbook preserves the reasoning behind every part — why the proxy reads JSON-RPC payloads
instead of bytes, why the scheduler advances virtual time to the *start* tag and not the
finish tag, why the controller sweeps the admission cap *downward* to find a knee, why a
conservative static cap also passes and what that means for the honesty of the claim. It is
written for the reader who has forgotten all of it.

It is deliberately **self-contained**. Where it needs queueing theory, it teaches queueing
theory. Where it needs weighted fair queuing, it derives it. You should be able to defend
every design decision after reading this without opening the source — and then, when you do
open the source, land on the exact line.

## Who this is for

- **Future you**, six months on, reopening the repository.
- **A new collaborator** who must extend the system without breaking its invariants.
- **An advisor or reviewer** who wants the full derivation behind a paper claim.
- **A systems student** using MCP-QoS as a worked example of measurement-driven design.

Prerequisites: comfort reading Python and a little probability. Everything else is taught.

## How the handbook is organized

Four volumes, fourteen chapters, ~70 pages.

- **Volume I — Foundations.** What MCP is, the exact failure mode (the latency cliff), why
  existing proxies and static QoS do not solve it, and the minimum queueing / scheduling /
  admission / control theory needed to reason about the rest.
- **Volume II — Architecture & Implementation.** The system as built: the payload-semantic
  data plane, the QoS Placement Controller (the headline contribution), and the calibrated
  digital twin. Code walkthroughs at `file:line`.
- **Volume III — Evaluation.** The gates (G0–G7), the experiments (E1–E13, including blind
  capacity identification and a mechanism ablation with an opaque-limiter baseline), the results,
  and the statistical method — including an honest account of what the results do *not* show.
- **Volume IV — Lab, Deployment, Future.** The React Research Lab, how to operate and deploy
  the system, related work, limitations, and open research directions.

Read Volumes I→IV in order the first time. Afterward, treat it as a reference: each chapter
closes with **Key takeaways**, **Design decisions**, comparison tables, **References**, and
**Links to the implementation**.

## Notation and conventions

| Symbol | Meaning |
|---|---|
| `N` | number of concurrently-active agents (closed-loop population) |
| `c` | a backend's true service concurrency (e.g. Postgres pool size) |
| `S` | mean service time of one backend operation (seconds) |
| `Z` | mean *think time* — the gap between an agent's completion and its next call |
| `R(N)` | mean response time at population `N` |
| `X(N)` | throughput (completions/second) at population `N` |
| `U` | utilization (fraction of capacity in use) |
| `N*` | the *contention-migration knee*, `N* = c·(1 + Z/S)` (Ch. 2, 4) |
| `p50 / p95 / p99` | latency percentiles (the 99th is the SLO-facing tail) |
| `J` | the controller objective, `J = Σ_π v_π · β_π` (Ch. 7) |
| `β_π` | predicted SLO compliance of tier `π` (a sigmoid of the p99 margin) |
| `v_π` | the *value* (weight) of tier `π`: interactive 1.0, batch 0.6, background 0.2 |
| WFQ / SFQ | (Start-time) Weighted Fair Queuing — the proxy scheduler |
| QPC | QoS Placement Controller — the online controller (contribution C-A) |
| SLO | Service-Level Objective (e.g. *interactive p99 ≤ 150 ms at 99% compliance*) |
| tier `π` | a priority class: `interactive`, `batch`, or `background` |

**Code references** look like [`dataplane/scheduler.py:84`](../dataplane/scheduler.py) — a
path plus a line number that points into the actual repository.

**Honesty markers.** Passages headed ⚖️ *Honest scope* state precisely what a claim does and
does not cover. The project's governing principle is: *surface only real data; never fabricate
metrics; do not overstate results.* The handbook holds to it. In particular, the central
result is framed as **adaptation without foreknowledge**, not "QPC beats every static config"
— because it does not, and Chapter 10 shows exactly where.

## A one-paragraph tour

Agents speak MCP (JSON-RPC `tools/call`) to shared MCP servers, which sit in front of bounded
backends — a Postgres pool of size `c`, a rate-limited API. Under load, requests queue *inside*
those backends where a byte-level proxy cannot see them, and interactive tail latency
explodes. MCP-QoS inserts a **payload-semantic proxy** that reads each call's method and a tier
header to classify it (tier / cost / effect / backend), then schedules with **weighted fair
queuing** and enforces a **per-backend admission cap**. Above the proxy, the **QoS Placement
Controller** watches telemetry, **identifies each backend's true concurrency `c` by probing**,
and re-places the WFQ weights and admission caps online to maximize weighted SLO attainment `J`
— recovering even when the backend's capacity is cut mid-run. A **calibrated SimPy digital
twin** extends the study to thousands of agents. That is the whole system; the rest of this
book is why each piece is the way it is.

---

*Next: Volume I, Chapter 1 — MCP and the tool-serving layer.*
