# Chapter 2 — The Problem: The Latency Cliff

> *Rising load does not degrade a shared backend gracefully. It falls off a cliff — and it
> takes the wrong tier down with it.*

Chapter 1 established that the scarce resource is a **bounded backend** shared by many agents.
This chapter shows what goes wrong: the specific, sharp, reproducible failure that motivates
the entire system. We build it from first principles, name the exact load at which it happens,
and explain why the important work is the work that starves.

---

## 2.1 The setting, precisely

Fix the workload the way the experiments do. A population of `N` agents runs **closed-loop**:
each agent issues a `tools/call`, waits for the reply, *thinks* for a mean time `Z`, then calls
again. Every call reaches the same backend, which serves at most `c` calls at once (a Postgres
pool of size `c`, or an API admitting `c` concurrent requests). One call occupies the backend
for a mean service time `S`.

Closed-loop is the right model for agents: an agent cannot fire its next tool call until its
last one returns (the model is blocked on the result). This differs from an open-loop web
server where requests arrive independently — and it matters, because in a closed loop the
system cannot build an unbounded backlog; instead it exhibits the sharp *saturation knee* we
are about to derive.

Three tiers share this backend:

| Tier | Who | SLO target | Value `v` |
|---|---|---|---|
| **interactive** | a human waiting in an IDE / chat | p99 ≤ 150 ms @ 99% | 1.0 |
| **batch** | a bulk job that should be timely | p99 ≤ 500 ms @ 95% | 0.6 |
| **background** | a cron/indexer, latency-insensitive | p99 ≤ 2000 ms @ 50% | 0.2 |

The interactive tier is the one a person feels. The background tier is a flood.

## 2.2 Why it is a cliff, not a slope

Intuition first, then the number. While the backend is **under-utilized** (`N` small), a new
call finds a free server slot and is served in `~S`. Response time barely moves as you add
agents. But there is a hard ceiling on throughput: the backend can complete at most `c/S`
calls per second. Once the offered load reaches that ceiling, **every additional agent's call
must wait for a busy slot to free up.** Waiting time is now added on top of service time, and
it grows *linearly with `N`* — because in a closed loop, `N` requests are chasing `c` servers.

So response time `R(N)` has two regimes joined by a knee:

```
 R(N)
   │                                             ╱   ← saturated: R grows ~linearly
   │                                          ╱       (queueing dominates; slope ≈ S/c)
   │                                       ╱
   │  ────────────────────────────────╳ ← the knee N*  (utilization hits ~1)
   │  ~S  (flat: plenty of free slots)  
   │____________________________________________________  N
                       N*
```

The transition is sharp because utilization `U(N)` saturates *abruptly* near `U=1`: below the
knee almost every call is served immediately; above it almost every call queues. There is very
little "gently getting slower" in between. That abruptness is the cliff.

**The knee has a closed form.** For a closed system with `c` servers, mean service `S`, and
mean think time `Z`, the saturation population is

> **`N* = c · (1 + Z/S)`**

Read it as: each of the `c` servers can keep `(1 + Z/S)` agents busy — one being served, `Z/S`
of them thinking — so the system stays unsaturated up to `c·(1+Z/S)` agents and saturates
beyond. Chapter 4 derives this from Mean Value Analysis; the project's exact load-dependent MVA
predicts `R(N)`, `X(N)`, and this `N*` in [`control/qnetwork_model.py`](../../control/qnetwork_model.py),
and Gate G3 validates it against the testbed to **2.65% MAPE** (7.4% in historical initial calibration).

The practical content of `N*`: it depends on `c`. **Halve the pool and you halve the knee.** A
deployment that was comfortably below `N*` yesterday can be past it today because a DBA shrank
the pool — with no change in load. This is why capacity cannot be assumed constant (Chapter 7,
E9).

## 2.3 The measured cliff (E1)

Theory says "cliff"; the testbed shows one. Experiment E1 drives the reference server backed by
a real Postgres pool of size 8 and sweeps `N`:

| `N` | interactive p99 |
|---:|---:|
| 1 | ~12 ms |
| … | … |
| 64 | **~1451 ms** |

Interactive tail latency degrades by **~120×** across the sweep. At `N=1` the agent has the
pool to itself and sees raw service time. By `N=64` the offered load is far past `N*` for `c=8`,
so nearly every call sits in the pool's wait queue behind seven others. The published figure is
`results/figures/f1_degradation.*`, regenerated from saved CSVs (never hand-typed). This is
Gate **G1** — reproduce the degradation — and it passes for the real cliff.

![Figure F1 — the latency cliff](../assets/f1_degradation.png)

*Figure F1 — E1 degradation (Postgres pool = 8). Interactive p99 is flat below the pool size,
then climbs steeply once concurrency crosses the knee `N*` — ~12 ms (N=1) → ~1451 ms (N=64).*

## 2.4 The part that makes it a *QoS* problem: contention migration

Here is the subtlety that byte-level thinking misses. Suppose you *do* put a proxy in front of
the server and it schedules fairly. Where does a call actually wait?

- **Below the backend's capacity**, the proxy can admit everything; calls wait (if at all) *in
  the proxy's queue*, which the proxy can reorder by tier.
- **Above capacity**, if the proxy keeps forwarding, the calls wait *inside the backend* — in
  the pool's connection wait-queue — which is **FIFO and invisible to the proxy.** Once a
  request is handed to the backend, the proxy has lost control of it.

This is **contention migration**: as load rises, the bottleneck *moves* from the proxy's queue
(reorderable) into the backend's queue (not reorderable). The moment it migrates, tier priority
evaporates — an interactive call handed to a saturated pool waits behind whatever background
calls got there first, exactly as under FIFO.

```
   Under capacity                    Over capacity  (contention has migrated)
   ┌────────┐  reorderable          ┌────────┐            ┌──────────────┐ FIFO, opaque
   │ proxy  │──▶ backend (idle)     │ proxy  │──▶ ▶ ▶ ▶ ▶ │ backend pool │  ← interactive
   │ queue  │    slots free         │ queue  │  admits    │  wait-queue  │    stuck behind
   └────────┘                       └────────┘  too much  └──────────────┘    background
        ▲ WFQ helps here                 ▲ WFQ is bypassed — the queue is downstream
```

The design consequence is decisive and is the reason **admission control** exists in this
system: to keep priority meaningful, the proxy must *not* forward more than the backend can
serve concurrently. It must hold the surplus in its own queue — where WFQ still governs order —
by admitting at most `c` calls into the backend at a time. **Scheduling without admission is a
mirage; the two are inseparable.** (Chapter 6 implements both; Chapter 3 explains why proxies
that lack payload semantics cannot even attempt this.)

And this is precisely why the controller must *know `c`*: set the admission cap above the true
concurrency and contention migrates anyway; set it too far below and you waste capacity. Since
`c` is unknown and changes at runtime, it must be **discovered online** — the thesis of
Chapter 7.

## 2.5 Who faces this, concretely

This is not a toy. The pattern appears wherever agents share tools:

- **A shared analytics database.** A team's interactive "ask-your-data" agent and a nightly
  reporting agent both reach Postgres through the same MCP server. The report's heavy
  aggregations saturate the pool; the human's simple lookups fall off the cliff.
- **A rate-limited third-party API.** Many agents call the same vendor API through one MCP
  server; the vendor admits `c` concurrent calls and 429s the rest. A background enrichment job
  consumes the budget; interactive calls time out or retry into the same wall.
- **A multi-tenant agent platform.** One tenant's batch workload degrades every other tenant's
  interactive latency because they share a backend — a **noisy-neighbour** failure at the tool
  layer.

In all three the shape is identical: **a bounded shared backend, a mix of latency-critical and
latency-tolerant callers, and FIFO forwarding that treats them as equals.**

## 2.6 Why FIFO is the villain

Default forwarding — what a plain reverse proxy or the MCP server's own pool does — is
first-in-first-out: every request has equal priority. Under the cliff, FIFO is actively
harmful, because the *background flood is numerically dominant*. If background issues 10× the
calls of interactive, then in a FIFO queue an interactive call waits, on average, behind ~10
background calls. FIFO does not merely fail to help the important tier; it **systematically
starves it in proportion to how loud the unimportant tier is.**

The fix is not "add capacity" (you rarely can, on demand, and the DBA just took some away). The
fix is to **decide whose call goes next** — priority/weighted scheduling — *and* to **keep that
decision meaningful** — admission control so the decision isn't overridden downstream. That is
QoS, and Chapter 4 gives the theory for both halves.

---

## Key takeaways

- Under closed-loop load a shared bounded backend does not slow gracefully; it **falls off a
  cliff** at the knee **`N* = c·(1 + Z/S)`**. Measured: interactive p99 ~12 ms → ~1451 ms
  (Postgres pool = 8, E1 / Gate G1).
- The knee scales with `c`. **Capacity is not constant** — shrinking the pool moves the cliff
  with no change in load.
- **Contention migrates**: past capacity the bottleneck moves from the proxy's (reorderable)
  queue into the backend's (FIFO, opaque) queue, and tier priority evaporates. Therefore
  **scheduling requires admission control** to stay meaningful.
- FIFO doesn't just fail the interactive tier — it **starves it in proportion to the background
  flood's volume.**
- Because the right admission cap is `≈ c` and `c` is unknown and time-varying, the system's
  central need is to **discover `c` online** (Chapter 7).

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Model the workload as closed-loop | Agents block on results; produces the real saturation knee | Open-loop Poisson (wrong dynamics; no knee) |
| Target the **p99**, not the mean | The cliff lives in the tail; users feel the tail | Mean latency (hides the failure entirely) |
| Pair scheduling with admission | Priority is void once contention migrates downstream | WFQ alone (bypassed above capacity) |
| Treat `c` as unknown & dynamic | DBAs resize pools; APIs retighten limits at runtime | Static cap = pool size (fails on mismatch, E7) |

## References

- Little, J.D.C., *A Proof for the Queuing Formula L = λW* (1961).
- Reiser & Lavenberg, *Mean-Value Analysis of Closed Multichain Queuing Networks* (1980) — the
  basis of `N*` (Chapter 4).
- Project figure `results/figures/f1_degradation.*`; Gate G1 in [`docs/07-experiments-and-gates.md`](../../docs/07-experiments-and-gates.md).

## Links to the implementation

- Closed queueing-network model & `N*` — [`control/qnetwork_model.py`](../../control/qnetwork_model.py)
- Real bounded-pool contention — [`mcp_servers/reference_server.py:156`](../../mcp_servers/reference_server.py)
- The E1 degradation harness — [`experiments/`](../../experiments/) (`load_generator` sweep)

---

*Next: Chapter 3 — why the obvious fixes (opaque proxies, static QoS, existing schedulers and
cluster managers) do not solve this, framed as a comparison you can defend.*
