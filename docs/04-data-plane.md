# 04 — Data Plane

The data plane is the request path: everything that touches a live JSON-RPC call. It lives
in [`dataplane/`](../dataplane/) and is a single FastAPI app in front of unmodified,
stateless MCP servers. It has two modes selected by `QOS_ENABLED`, so every experiment can
A/B the *same* workload.

## The proxy — [`dataplane/proxy.py`](../dataplane/proxy.py)

A transparent JSON-RPC proxy. Each `POST /mcp` request:

1. Reads the raw body and parses JSON (nanosecond timestamps around each stage).
2. **Classifies** the call (see below).
3. If `qos_enabled`:
   - optional **token-bucket** policing,
   - acquires a **WFQ + per-backend admission** slot (this is where a call may wait).
4. **Forwards** the raw bytes to the target MCP server over a shared `httpx` client.
5. **Releases** the admission slot.
6. **Decomposes** the timing and appends a `Sample` to the JSONL trace and the rolling
   telemetry window.
7. Returns the server's payload unchanged, with the original status code.

### Modes

| `QOS_ENABLED` | Behavior |
|---|--|
| `0` (baseline) | Pass-through FIFO: classify + measure + forward. No queuing, no admission. |
| `1` (qos) | classify → [token bucket] → WFQ + per-backend admission → forward → release. |

`QOS_ENABLED` sets the *initial* mode; at runtime the controller can flip it via
`POST /control/config`.

### Latency accounting

The proxy records, per request:

- `serialize_ms` — parse the incoming JSON-RPC.
- `queue_ms` — time spent waiting in the WFQ admission queue (0 in baseline).
- `exec_ms` — forward + backend execution, measured at the proxy.
- `server_exec_ms` — execution time the backend reports (includes its internal pool-acquire
  queue).
- `parse_ms` — parse the response.
- `proxy_overhead_ms` — everything that is *not* the forwarded call and *not* WFQ queuing:
  `total − exec − queue`. This is the number Gate G2 (<5 ms) checks (measured **0.35 ms**
  p99, single-agent idle).
- `total_ms` — end to end at the proxy.

### The `/control` API (Phase 4)

Two endpoints make the proxy runtime-controllable by the control plane:

**`GET /control/state?window_s=5.0`** — aggregates the rolling window (last `window_s`
seconds) and returns:

```jsonc
{
  "config": { "qos_enabled": true,
              "weights": {"interactive": 8, "batch": 5, "background": 1},
              "gates": {"postgres": {"capacity": 8, "in_flight": 8, "waiting": 30}} },
  "per_tier":   { "interactive": {"n":…, "rate_rps":…, "ok_frac":…,
                                  "mean_ms":…, "p50_ms":…, "p95_ms":…, "p99_ms":…,
                                  "mean_queue_ms":…}, … },
  "per_backend":{ "postgres": {"n":…, "rate_rps":…, "mean_server_ms":…,
                               "p10_server_ms":…, "min_server_ms":…,
                               "mean_exec_ms":…, "mean_queue_ms":…}, … },
  "mix":        { "interactive": {"postgres": 24, "fs": 16}, … }   // tier → backend → count
}
```

The rolling window is a `collections.deque(maxlen=50_000)` of
`(wall_ts, tier, backend, total_ms, queue_ms, exec_ms, server_exec_ms, ok)` tuples;
`/control/state` filters by timestamp and aggregates on demand. `per_backend` exposes the
low quantile and minimum server time — the estimator uses these to separate true service
time from internal queueing.

**`POST /control/config`** — applies any subset of `{qos_enabled, weights, caps}`
immediately. Requests already in flight are unaffected. Returns the applied config +
current gate snapshot.

```bash
curl -X POST localhost:8000/control/config -H content-type:application/json \
  -d '{"qos_enabled":true,"weights":{"interactive":10,"batch":4,"background":1},"caps":{"postgres":3}}'
```

## The classifier — [`dataplane/classifier.py`](../dataplane/classifier.py)

Turns `(headers, JSON-RPC body)` into a `Classification`:

```python
Classification(tier, cost_class, effect_class, backend_id, dedup_key, tool)
```

- **tier** — from the `X-Agent-Tier` header, one of `interactive`/`batch`/`background`;
  defaults to `interactive` if missing/invalid. (Phase-2+ adds a call-rate fallback, CN4.)
- **effect_class** — READ / WRITE / EXTERNAL, from a static per-tool map (Phase-2+ prefers
  MCP tool annotations where present).
- **cost_class** — S / M / L, from a static per-tool map (Phase-2+ predicts from argument
  features + per-`(tool, arg-sig)` EWMA).
- **backend_id** — which shared backend the tool hits (`postgres` / `external_api` / `fs`),
  the key that enables **backend-aware admission**.
- **dedup_key** — a hash of `(tool, normalized args)` set only for idempotent READs, enabling
  single-flight coalescing (Phase-2+).

This is the capability an opaque API-layer proxy structurally lacks: it reads the typed call,
so it knows the backend and cost *before* forwarding.

### The static tool tables (current slice)

| tool | effect | cost | backend |
|---|---|---|---|
| `file_read` | READ | S | `fs` |
| `db_query_simple` | READ | M | `postgres` |
| `db_query_complex` | READ | L | `postgres` |
| `slow_api` | EXTERNAL | L | `external_api` |
| `write_record` | WRITE | M | `postgres` |

## The scheduler — [`dataplane/scheduler.py`](../dataplane/scheduler.py)

Two coupled mechanisms, both of which an opaque proxy cannot provide because it does not
know the backend:

### 1. Per-backend admission control (CN2/CN3)

One admission gate per `backend_id`, with a capacity roughly equal to the real backend's
concurrency (Postgres pool size, API-stub concurrency). The proxy caps in-flight forwards to
a backend at its capacity, so the shared backend is not driven past its knee. Only the class
hitting the hot backend is throttled.

Default capacities (overridable via `QOS_CAP_<BACKEND>` env or the controller):

| backend | default capacity |
|---|--:|
| `postgres` | 8 |
| `external_api` | 8 |
| `fs` | 64 |
| unknown | 32 |

### 2. Virtual-time WFQ (SFQ / WF2Q+ intuition)

Waiters for a full gate are released in **increasing virtual-finish-tag** order. A tier's
tag increment is `1 / weight`, so higher-weight tiers accrue smaller increments, get served
sooner, and see a bounded delay relative to an idealized fair share (the Parekh–Gallager
intuition — used for internal correctness, not claimed novel).

Default weights: `interactive 8 / batch 5 / background 1`. These are a *default only* — the
controller overwrites them at runtime via `set_weights()`.

### Runtime mutability (Phase 4)

The scheduler exposes controller actuators:

- `set_weights(weights)` — replace per-tier WFQ weights (takes effect on the next tag).
- `WFQAdmission.set_capacity(backend_id, capacity)` — change a gate's capacity. Increasing
  it admits waiting requests immediately in WFQ order; decreasing it lets `in_flight` drain
  naturally (the `release()` path sheds a slot instead of handing it over when over cap).
- `WFQAdmission.snapshot()` — read-only gate state (`capacity`, `in_flight`, `waiting`) for
  the control plane.

The gate hands a freed slot **directly** to the highest-priority waiter (the slot count is
conserved), so there is no thundering herd.

## Token bucket — [`dataplane/token_bucket.py`](../dataplane/token_bucket.py)

Classic per-tier token bucket (capacity + refill rate), optional and **off by default**
(`TOKEN_BUCKET_ENABLED=1` to enable) so the WFQ + admission effect is measured cleanly. Per
tier: `(capacity, refill/sec)` = interactive `(20, 10)`, batch `(10, 3)`, background
`(5, 0.5)`. The single-proxy version here is algorithmically identical to a Redis-Lua
multi-proxy version (a scale concern).

## Latency decomposer — [`dataplane/decomposer.py`](../dataplane/decomposer.py)

Defines the `Sample` dataclass (the per-request record above) and `TraceWriter`, a
thread/async-safe append-only JSONL writer. Trace path is `MCP_TRACE_PATH`
(default `results/scratch/proxy_trace.jsonl`). This feeds figure F2 (latency decomposition, CN5) and
the online estimator. Phase-1+ swaps JSONL for Parquet in the analysis pipeline.

## What flows where

```
request → classify ──────────────▶ (tier, cost, effect, backend)
        → [token bucket] ────────▶ per-tier policing (optional)
        → WFQ gate.acquire(backend, tier) ─▶ wait in virtual-time queue → queue_ms
        → forward to MCP server ─▶ exec_ms, server_exec_ms
        → gate.release() ────────▶ hand slot to next highest-priority waiter
        → decompose ─────────────▶ JSONL trace  +  rolling window (→ /control/state)
```
