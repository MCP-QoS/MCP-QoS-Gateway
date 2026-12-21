# Chapter 13 — Deployment & Operations

> *How to run it, how it fails safely, how it would map onto a cluster — and how to debug it when
> a placement looks wrong.*

This chapter is the operator's manual: the build/run surface, the configuration knobs, the
failure-recovery behaviour already built in, the (honest) gap to a production cluster, and a
debugging methodology grounded in the system's own audit trails. It assumes Volumes I–III.

---

## 13.1 Running the stack

Everything is driven by the `Makefile`. The two loops you actually use:

```bash
# --- Python env ---
make venv                 # python3 -m venv .venv && pip install -r requirements.txt

# --- The Research Lab (UI) ---
make lab-build            # build lab/web → dist
make lab                  # FastAPI serves UI + telemetry at http://127.0.0.1:8100
make lab-web              # OR: Vite dev server on :5175 (HMR), proxies /api /ws /paper → backend

# --- Gates / experiments (need local Postgres on :5433 via `make pg-local`) ---
make smoke   # G0     make e6  # G3 (model)     make e7  # G4 (QPC vs static, headline)
make e8      # G5     make e9  # G6 (shift)     make e11 # real off-the-shelf MCP servers

# --- Paper artifacts (from saved results/, no stack needed) ---
make paper                # → results/figures/*.{pdf,png} + results/tables/evaluation.md
```

The stack is a handful of independent processes (Chapter 5): the MCP reference server (`:8001`),
the API stub (`:8002`), the proxy (`:8010`), and — when adapting — the QPC controller. The lab's
`lab/server.py` spawns exactly these as child processes, so the GUI and the Makefile run the same
topology.

**Frontend verify loop** (do this before trusting a UI change):
`cd lab/web && npx tsc --noEmit && npm run build`, then serve a fresh build with
`uvicorn lab.server:app --port 8150` (static build — reload after changes; Vite `:5175` has HMR).

## 13.2 The configuration surface

Nearly everything is environment-driven; the controller mutates only the first two at runtime.

| Variable | Component | Meaning |
|---|---|---|
| `QOS_ENABLED` | proxy | `0` baseline / `1` QoS (controller-mutable) |
| `TOKEN_BUCKET_ENABLED` | proxy | per-tier rate policing (default off) |
| `MCP_SERVER_URL` | proxy | forward target (default `:8001/mcp`) |
| `MCP_TRACE_PATH` | proxy | decomposition trace output |
| `QOS_CAP_<BACKEND>` | scheduler | initial per-backend admission cap override |
| `DATABASE_URL`, `PG_POOL_MAX` | reference server | Postgres DSN + **the contention knob** (pool size = `c`) |
| `DB_COMPLEX_FACTOR` | reference server | scales heavy-query CPU so the pool can be saturated |
| `API_STUB_URL` | reference server | rate-limited API target (else simulated) |

The proxy's runtime surface (`POST /control/config`) accepts `{qos_enabled, weights, caps}`; the
gate ids are canonical `postgres` / `external_api` / `fs`. That is the entire live-tunable surface
— small on purpose (Chapter 5).

## 13.3 Failure recovery, already built in

The system degrades gracefully by design — three mechanisms worth knowing operationally:

- **Safe controller fallback.** If the controller can't reach the proxy (or telemetry is empty)
  for `fallback_after` (5) consecutive intervals, it **re-applies the last-known-good config**
  ([`qpc_controller.py:160`](../../control/qpc_controller.py)). A controller crash or network blip
  leaves the proxy at a sane placement, not an arbitrary one.
- **Graceful backend degradation.** The reference server *simulates* backend latency if Postgres
  or the API stub aren't up ([`reference_server.py:83`](../../mcp_servers/reference_server.py)), so
  the stack boots for demos without external services. (Measured experiments still require the real
  Postgres — the simulation is for liveness, not contention.)
- **Clean cap changes under load.** A mid-run cap *decrease* drains via the scheduler's shed-branch
  (Chapter 6) rather than dropping in-flight requests; a cap *increase* admits queued waiters in
  WFQ order. So actuation never sheds work abruptly.

## 13.4 Scaling out: single-proxy today, the multi-proxy path

The data plane is **in-process / single-proxy by design** (asyncio) — sufficient for the study and
for a single-node deployment. Two honest scale notes are recorded in-code:

- **Distributed WFQ.** The SFQ algorithm is identical across proxies; multi-proxy fairness needs a
  shared virtual-time / coordination layer. The scheduler comment flags Redis as the path; the
  *algorithm* doesn't change, only where the state lives.
- **Shared rate policing.** The token bucket would need a **Redis-Lua** implementation for a shared
  budget across proxies (a single-node bucket can't police a cluster-wide rate).
- **The K-replica actuator.** The controller *carries* a `k_replicas` field in its placement and
  the optimizer notes that OR-Tools MILP becomes worthwhile once the scale-out dimension is
  actuated ([`optimizer.py:17`](../../control/optimizer.py)); on a cluster it maps to a Deployment
  scale call whose delay is modeled as extra dwell. **Today `K` is fixed to 1 locally** — this is
  the P7 (physical cluster) gap, stated plainly.

⚖️ **Honest scope.** There is **no real k8s multi-node deployment** — sim sweeps reach 2000 agents
(Chapter 8) but a physical cluster is future work. Helm charts / operators are not built. The
design is *cluster-ready* in shape (stateless proxy, external actuator boundary, a carried replica
knob), not *cluster-proven*.

## 13.5 A debugging methodology

When a placement looks wrong, the system is built to be *inspectable* — do not guess, read its
own logs:

1. **`GET /control/state`** — the ground truth the controller sees. Check per-backend
   `mean_server_ms` vs the service floor (is it *actually* saturated?), the gate snapshot
   (`in_flight`, `waiting`, `capacity`), and per-tier p99. If the state is wrong, the estimator is
   the suspect, not the optimizer.
2. **`results/**/qpc_log*.jsonl`** — one line per interval: the probe phase/cap per backend, the
   estimates, the proposal + predicted objective, the incumbent objective, and the applied config.
   This tells you *why* a placement was (or wasn't) changed — e.g. `identifying: true` means the
   probe owns the caps and the optimizer is intentionally frozen.
3. **The decomposition trace** (`results/*trace*.jsonl`) — per-call `queue_ms` vs `exec_ms` vs
   `proxy_overhead_ms`. If interactive p99 is high, this says whether it's *queueing* (WFQ/admission
   tuning) or *backend service* (a real capacity problem) — a distinction that turns a vague
   "it's slow" into a specific fix.

Common failure signatures and their cause: *probe settles too low* → check the `in_flight ≤ cap`
guard and `_cap_streak` in the estimator (a drain transient recorded a high `X` at a low cap);
*placement oscillates* → hysteresis `epsilon`/`dwell` too small; *interactive not protected under a
flood* → verify the SFQ start-tag invariant (Chapter 6) hasn't regressed; *controller reverts to a
static-looking config* → check for the 5-miss safe fallback firing (proxy unreachable).

---

## Key takeaways

- The stack is a few independent processes driven by the `Makefile`; `lab/server.py` spawns the
  same topology for the GUI. Proxy on **:8010**, local Postgres on **:5433**.
- The live-tunable surface is tiny and deliberate: `POST /control/config {qos_enabled, weights,
  caps}` plus env for initial values and the **contention knob** `PG_POOL_MAX`.
- **Failure recovery is built in**: 5-miss safe fallback to last-known-good, graceful backend
  simulation for liveness, and drain-not-drop cap changes.
- Scale-out is **single-proxy today**; distributed WFQ (Redis), shared rate policing (Redis-Lua),
  and the K-replica actuator are the documented path — **no real k8s cluster yet** (P7).
- **Debug by reading the system's own truth**: `/control/state`, the per-interval `qpc_log`, and
  the decomposition trace — each turns a guess into a specific cause.

## Design decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Env for init, `/control/config` for runtime | small live surface; clean actuation | a large mutable config API |
| Single-proxy asyncio | sufficient for the study; simple | distributed WFQ up front (premature) |
| Carry `K` but fix at 1 | cluster-ready shape without unbuilt infra | claim k8s support (untrue) |
| Safe fallback to last-known-good | a crash leaves a sane placement | fail open / fail to defaults (worse) |
| Graceful backend simulation | stack boots for demos | require all backends to boot anything |

## References

- Project docs: [`docs/03-getting-started.md`](../../docs/03-getting-started.md),
  [`docs/09-configuration.md`](../../docs/09-configuration.md).
- `CLAUDE.md` §12 (build & run), §14 (gotchas).

## Links to the implementation

- Build/run targets — [`Makefile`](../../Makefile)
- Runtime config & telemetry — [`dataplane/proxy.py`](../../dataplane/proxy.py) (`/control/*`)
- Safe fallback & audit log — [`control/qpc_controller.py`](../../control/qpc_controller.py)
- Graceful degradation — [`mcp_servers/reference_server.py`](../../mcp_servers/reference_server.py)

---

*Next: Chapter 14 — related work in depth, the limitations we carry openly, and the open research
directions that follow from them.*
