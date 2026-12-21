# Chapter 6 — Data Plane: Proxy, Classifier, WFQ/SFQ, Admission

> *The enforcer. It reads the payload, orders the queue by tier, and admits no more than the
> backend can serve. Every design choice here is downstream of one fact: once a request leaves
> the proxy, the proxy can no longer help it.*

This is the longest implementation chapter and the heart of the system. We walk the four
components in the order a request meets them — classify, (police), schedule+admit, decompose —
annotating the load-bearing code. Depth is concentrated on the scheduler, because that is where
the theory of Chapter 4 becomes twelve lines that either preserve or destroy priority.

---

## 6.1 Classification: reading the payload an opaque proxy can't

**File:** [`dataplane/classifier.py`](../../dataplane/classifier.py). **Job:** turn a raw
JSON-RPC call + headers into a `Classification` the scheduler and controller can act on.

The classifier is the capability an L4/L7 proxy structurally lacks (Chapter 3). It reads two
things — the `X-Agent-Tier` header and the JSON-RPC `params.name` — and produces four labels:

```python
@dataclass(frozen=True)
class Classification:
    tier: str          # interactive | batch | background   (priority class)
    cost_class: str    # S | M | L                          (service-class hint)
    effect_class: str  # READ | WRITE | EXTERNAL            (idempotency)
    backend_id: str    # postgres | external_api | fs       (which shared resource)
    dedup_key: str | None  # SHA1(tool+args)[:16] for READs — enables single-flight
    tool: str
```

Four static tables map a tool name to its effect, cost, and backend
([`classifier.py:19–61`](../../dataplane/classifier.py)). The key design points:

- **Tier is out-of-band.** It comes from the header, defaulting to `interactive` and validated
  against `{interactive, batch, background}` ([`classifier.py:77`](../../dataplane/classifier.py)).
  Making it a header keeps classification trivial for any client and keeps the *identity* of the
  caller (whose SLO applies) separate from the *content* of the call (what it costs).
- **Backend id is the admission key.** `backend_id` is what makes admission *per-backend*: the
  scheduler keeps one gate per distinct backend, so saturating Postgres never throttles the
  filesystem (`classifier.py:50`).
- **The dedup key is effect-typed.** Only READs get a dedup key — a SHA-1 of the tool plus
  canonicalized args ([`classifier.py:89`](../../dataplane/classifier.py)). Reads are idempotent,
  so identical concurrent reads *could* be collapsed to one backend call (single-flight); writes
  cannot. This key is the hook for the deferred "elision" lever (Chapter 3, §3.7); today it is
  computed and carried but not yet used to coalesce.

⚖️ **Honest scope.** The cost model is a *static per-tool table*. The honest roadmap (CN4) is to
replace it with an argument-feature + EWMA prediction and a call-rate fallback for dynamic
tiering. It is a table today because that is sufficient to demonstrate the contention phenomenon
and keeps the independent variable clean. Note the table already knows the **real** off-the-shelf
MCP tool names (`read_file`, `query`, …) so E11 works without code changes.

## 6.2 Token bucket: policing, off by default

**File:** `dataplane/token_bucket.py`. **Job:** optional per-tier rate policing. It is
**disabled by default** on the QoS path (`TOKEN_BUCKET_ENABLED=0`) and, when on, is purely
observational in the current design — the WFQ wait still governs ordering; the bucket just
records whether a tier is over its rate. The reason it exists at all is completeness (rate
policing is a classic QoS lever) and a documented note that a production multi-proxy deployment
would need a Redis-Lua bucket for a shared budget. For the single-proxy experiments, concurrency
admission (below) is the operative control, not rate.

## 6.3 The scheduler: WFQ/SFQ with the start-tag invariant

**File:** [`dataplane/scheduler.py`](../../dataplane/scheduler.py). **Job:** order waiters by
tier weight and admit at most `capacity` per backend. This is the most important file in the
data plane; §4.3 gave the theory, here is the machine.

### 6.3.1 One gate per backend

`WFQAdmission` holds a `_BackendGate` per `backend_id`, created lazily
([`scheduler.py:125`](../../dataplane/scheduler.py)). Each gate carries: an integer `capacity`
(the admission cap `c_b`, controller-mutable), an `in_flight` count, a heap of waiters, a system
virtual time `_vtime`, and a per-tier `_last_finish` tag map.

### 6.3.2 The tag function

```python
def _tag(self, tier: str) -> tuple[float, float]:
    w = WEIGHTS.get(tier, 1.0)
    start  = max(self._vtime, self._last_finish.get(tier, 0.0))
    finish = start + 1.0 / w
    self._last_finish[tier] = finish
    return start, finish
```

This is SFQ verbatim (§4.3): a request's **start tag** is the later of "now" (system virtual
time) and "when this tier's previous request finished," and its **finish tag** is the start plus
`1/weight`. A high weight ⇒ a small increment ⇒ tags stay small ⇒ served sooner. Interactive
(weight 8) advances its tag by `0.125` per request; background (weight 1) by `1.0`. That ratio
*is* the priority.

### 6.3.3 `acquire` — admit or enqueue, and the one critical line

```python
async def acquire(self, tier: str) -> float:
    async with self._lock:
        start, finish = self._tag(tier)
        if self.in_flight < self.capacity:
            self.in_flight += 1
            # Advance virtual time to the STARTING request's start tag — NOT its finish
            # tag. Advancing to finish tags lets a flooding low-weight flow drag vtime up
            # and erase a latency-sensitive flow's accrued priority, degenerating WFQ to
            # FIFO. (Masked while interactive was low-rate; a slow_api flood exposed it.)
            self._vtime = max(self._vtime, start)     # ← scheduler.py:89 — THE line
            return 0.0
        fut = loop.create_future()
        heapq.heappush(self._waiters, (finish, next(self._seq), fut, start))
    t0 = loop.time()
    await fut                                          # released when a slot is handed over
    return loop.time() - t0                            # queue wait, in seconds
```

Under capacity, the request is admitted and `_vtime` advances to its **start** tag. Over
capacity, it is pushed onto the waiter heap keyed by **finish** tag and the coroutine awaits a
future. Two subtleties:

1. **Order by finish, advance by start.** Waiters are dequeued in increasing *finish* tag
   (smallest = highest priority next), but `_vtime` only ever moves to the *start* tag of a
   request that actually enters service. This is the §4.3 invariant. If line 89 (and its twin in
   `release`) used the finish tag, a background flood would ratchet `_vtime` forward and the next
   interactive request's `start = max(_vtime, …)` would be dragged up with it — its weight
   advantage erased, WFQ collapsing to FIFO. The comment records that this was a *real* bug,
   masked until a high-rate `slow_api` flood exposed it in Phase 6.

2. **The returned value is real queue time.** `acquire` returns the seconds spent waiting, which
   the proxy records as `queue_ms`. This is *legitimate* delay (the request genuinely waited its
   turn) and is kept separate from proxy overhead — it is WFQ doing its job, not inefficiency.

### 6.3.4 `release` — hand the slot to the head of line

```python
async def release(self) -> None:
    async with self._lock:
        if self.in_flight > self.capacity:          # controller shrank the cap:
            self.in_flight = max(0, self.in_flight - 1)   # shed, don't hand over → drain to cap
            return
        if self._waiters:
            _finish, _seq, fut, start = heapq.heappop(self._waiters)
            self._vtime = max(self._vtime, start)    # served request's START tag
            if not fut.done():
                fut.set_result(None)                 # hand the slot directly to the winner
            return
        self.in_flight = max(0, self.in_flight - 1)
```

Release does **not** decrement `in_flight` when a waiter exists — it *hands the slot over* by
resolving that waiter's future, keeping the concurrency exactly at `capacity`. Note the first
branch: if the controller has *shrunk* the cap below the current in-flight count, release *sheds*
the slot instead of handing it over, so in-flight drains down to the new cap naturally. This is
how a mid-run cap decrease (a capacity probe step, or E9's shift response) takes effect without
dropping requests.

### 6.3.5 `set_capacity` — the actuator

```python
async def set_capacity(self, capacity: int) -> None:
    async with self._lock:
        self.capacity = max(1, int(capacity))
        while self.in_flight < self.capacity and self._waiters:   # increases: admit waiters now
            _finish, _seq, fut, start = heapq.heappop(self._waiters)
            self._vtime = max(self._vtime, start)
            self.in_flight += 1
            if not fut.done():
                fut.set_result(None)
```

A capacity *increase* immediately admits queued waiters in WFQ order; a *decrease* drains
naturally via the `release` shed-branch. This is the data-plane half of the control loop — the
controller's `POST /control/config {caps}` lands here through
[`proxy.py:147`](../../dataplane/proxy.py). Weights are even simpler: `set_weights` overwrites the
module-level `WEIGHTS` dict, taking effect on the very next `_tag` ([`scheduler.py:37`](../../dataplane/scheduler.py)).

### 6.3.6 The snapshot the controller reads

`WFQAdmission.snapshot()` exposes, per backend, `{capacity, in_flight, waiting}` with no locks
(read-only ints under the GIL) — this is what `/control/state` reports and what the estimator
turns into the offered population `N_b` and the saturation signal (Chapter 7).

## 6.4 Admission = keeping the queue where WFQ can see it

Step back from the code to the principle it serves (Chapter 2). The gate's `capacity` is the
admission cap. Its whole purpose is to ensure **no more than `c_b` requests are inside the
backend at once**, so that the *surplus waits in `_waiters` — ordered by WFQ — instead of in the
backend's opaque FIFO pool queue.** Scheduling and admission are one mechanism: the heap only
matters because the cap creates a backlog to order. Set the cap too high and the heap stays empty
while the backend's internal queue fills (priority lost); set it right (`≈ c`) and every waiting
request is under WFQ control. This is why the controller's central job is identifying `c`
(Chapter 7) — the cap is the single most consequential number in the data plane.

Per-backend separation matters here too: `postgres` saturating does not fill the `fs` gate,
because they are different `_BackendGate` instances with independent caps. Heterogeneous backends
were a stated novelty delta (Chapter 3) and this is where it lives — one `_DEFAULT_CAP` per
backend, each independently controllable ([`scheduler.py:44`](../../dataplane/scheduler.py)).

## 6.5 The decomposer: proving the proxy is cheap

**File:** `dataplane/decomposer.py`. **Job:** write a per-call latency breakdown to
`results/*trace*.jsonl`. The proxy times seven segments with `perf_counter_ns`
([`proxy.py:191–196`](../../dataplane/proxy.py)):

| Segment | Meaning |
|---|---|
| `serialize_ms` | read + parse the request body |
| `queue_ms` | **real WFQ wait** (from `acquire`) |
| `exec_ms` | the forwarded call to the MCP server |
| `server_exec_ms` | the server's own reported exec (includes its pool wait) |
| `parse_ms` | read + parse the response |
| `proxy_overhead_ms` | `total − exec − queue` — everything else |
| `total_ms` | end to end |

The decomposition answers the reviewer's question decisively: `proxy_overhead` **p99 = 0.35 ms**
(Gate G2). It also separates *deliberate* delay (`queue_ms`, WFQ protecting the tail) from
*backend* delay (`exec`/`server_exec`, the real work) — so when interactive p99 is 124 ms under
QPC, the trace shows how much is queueing vs. service, not a black box.

---

## Key takeaways

- The **classifier** reads `X-Agent-Tier` + JSON-RPC `method` to produce tier/cost/effect/backend
  + an effect-typed dedup key — the payload semantics an opaque proxy lacks.
- The **scheduler** is SFQ: order waiters by **finish** tag, advance virtual time by **start**
  tag. Getting that backwards degenerates WFQ to FIFO under a flood — the single most important
  invariant in the data plane ([`scheduler.py:89`](../../dataplane/scheduler.py)).
- **`release` hands the slot to the head of line** (keeping concurrency at `capacity`), and
  **sheds** on a shrunk cap so mid-run cap changes drain cleanly.
- **Admission and scheduling are inseparable**: the cap creates the backlog that WFQ orders;
  `cap ≈ c` keeps the queue in the proxy where priority is enforceable. Per-backend gates make
  heterogeneous backends independent.
- The **decomposer** proves proxy overhead is 0.35 ms p99 and separates deliberate queueing from
  real backend work.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Tier via header, not inference | trivial for clients; separates identity from content | infer tier from behaviour (deferred, CN4) |
| SFQ start-tag virtual time | preserves priority under floods (§6.3.3) | finish-tag update (starves interactive) |
| Hand-over on release, shed on shrink | exact concurrency; clean cap changes | decrement+recompete (races, wasted wakeups) |
| One gate per backend | heterogeneous backends stay independent | one global gate (cross-backend head-of-line) |
| Dedup key on READs only | idempotent reads are coalescible; writes aren't | dedup all (drops writes) / dedup none (no elision hook) |

## References

- Goyal, Vin, Cheng, *Start-time Fair Queueing* (SIGCOMM 1996) — the tagging discipline.
- Demers, Keshav, Shenker, *Analysis and Simulation of a Fair Queueing Algorithm* (1989).
- Project docs: [`docs/04-data-plane.md`](../../docs/04-data-plane.md).

## Links to the implementation

- Classifier — [`dataplane/classifier.py`](../../dataplane/classifier.py)
- Scheduler (SFQ + admission) — [`dataplane/scheduler.py`](../../dataplane/scheduler.py)
- Proxy (both modes, decomposition) — [`dataplane/proxy.py`](../../dataplane/proxy.py)
- Trace writer — [`dataplane/decomposer.py`](../../dataplane/decomposer.py)

---

*Next: Chapter 7 — the control plane. How the estimator turns telemetry into model inputs, how
the probe identifies capacity, and how the optimizer scores a placement. The headline
contribution.*
