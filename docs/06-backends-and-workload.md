# 06 — Backends & Workload

The whole point of MCP-QoS is **real contention**. This chapter covers the contended
backends and the load generators that drive them.

## The stateless reference MCP server — [`mcp_servers/reference_server.py`](../mcp_servers/reference_server.py)

A minimal, stateless JSON-RPC 2.0 server exposing `tools/call` and `tools/list`. It routes
tools to real, contended backends:

| tool | effect | backend | work |
|---|---|---|---|
| `file_read` | READ | local | fast local work, no shared backend |
| `db_query_simple` | READ | Postgres | point/index lookup (`count(*) … WHERE topic = $1`) |
| `db_query_complex` | READ | Postgres | aggregation over ~50k rows (`GROUP BY topic … LIMIT 20`) |
| `write_record` | WRITE | Postgres | `INSERT INTO events` (effectful) |
| `slow_api` | EXTERNAL | API stub | HTTP call to the rate-limited stub |

**Where the contention comes from:** a **bounded asyncpg pool** (`min=1, max=PG_POOL_MAX`).
When more than `PG_POOL_MAX` requests want a connection, they *block on `pool.acquire()`* —
real queueing, tunable by one knob. Likewise the API stub has bounded concurrency.

**Statelessness** (2026-07-28 spec): no `Mcp-Session-Id` required.

**Graceful fallback:** if `DATABASE_URL` is unset (or asyncpg/connect fails), the DB tools
fall back to simulated latency; if `API_STUB_URL` is unset, `slow_api` is simulated. So the
single-machine slice runs with zero external services — but you won't see the real cliff
without a real backend.

**`DB_COMPLEX_FACTOR`** (default 1): how many times `db_query_complex` scans the `docs` table
in one statement (via a `generate_series` cross join). Modern Postgres aggregates 50k rows in
~5 ms, too fast for the pool to saturate before the proxy event loop does. `DB_COMPLEX_FACTOR=8`
restores a realistic ~40 ms heavy-analytics service time without touching the schema or faking
latency with sleeps. E7 sets this automatically.

Each response reports `server_exec_ms` (the server-measured execution time, *including*
pool-acquire wait), which the proxy uses for latency decomposition and the estimator uses to
separate service time from internal queueing.

## Postgres — [`backends/postgres/schema.sql`](../backends/postgres/schema.sql)

Two tables:

- `docs (id, topic, body, score)` — seeded with **50,000 rows** across 200 topics, so
  `db_query_complex` does real aggregation work (not a trivial `SELECT 1`). Indexed on `topic`.
- `events (id, agent_id, payload, created_at)` — where effectful `write_record` inserts land.

The bounded connection pool in the server (not Postgres itself) is the contention knob and the
resource the contention-migration study (CN3) measures.

**Two ways to run it** (both on host port **5433** to avoid clashing with a local 5432):

- `make pg` — a throwaway Docker container, seeded from the schema.
- `make pg-local` — a Docker-free throwaway cluster under `.localpg/` using an installed
  Postgres server (no daemon needed, trust auth, current OS user is superuser). Override the
  binary path with `PGBIN`. Tear down with `make pg-local-down`.

## The rate-limited API stub — [`backends/api_stub/server.py`](../backends/api_stub/server.py)

A second backend *type* with no external dependency: a bounded-concurrency server that
produces a genuine latency cliff. Model:

- semaphore of size **C** (`API_CONCURRENCY`, default 8) — in-flight slots.
- bounded wait queue of size **K** (`API_QUEUE_MAX`, default 64).
- service time `~ Normal(API_BASE_MS=80, API_JITTER_MS=20)`.

Past `C` concurrent calls, requests queue; past `K` waiting, they are rejected with **HTTP 429**
(real load shedding). This is an **M/M/c/K-style** station — the real contention the
asyncio-sleep slice lacked, and the resource the proxy's backend-aware admission (CN2) and
contention-migration study (CN3) act on. Run with `make api` (`:8002`).

## Load generators — [`load_generator/`](../load_generator/)

### Tier profiles — [`profiles.py`](../load_generator/profiles.py)

Each tier is a `Profile(calls_per_session, inter_call_delay_ms, tool_mix)`:

| tier | calls/session | think time | tool mix |
|---|--:|--:|---|
| **interactive** | 10 | 500 ms | file_read 0.4, db_query_simple 0.4, db_query_complex 0.2 |
| **batch** | 50 | 10 ms | db_query_simple 0.5, db_query_complex 0.3, write_record 0.2 |
| **background** | 100 | 5 ms | slow_api 0.5, db_query_simple 0.5 |

Interactive is low-volume and latency-sensitive (long think time); batch and background are
high-volume and throughput-oriented (short think time). This is what makes the tiers *compete*
for the shared backend.

### Async runner — [`runner.py`](../load_generator/runner.py)

The E1 driver: spawns N concurrent agents in **one** asyncio event loop, each running a
session of tool calls sampled from its tier's mix, records per-call latency/success to CSV,
and prints p50/p95/p99. Good for single-tier degradation sweeps.

```bash
python -m load_generator.runner --n 20 --tier interactive --calls 10 \
    --target http://127.0.0.1:8000/mcp --out results/e01/e1_n20.csv
```

### Multi-process runner — [`mp_runner.py`](../load_generator/mp_runner.py)

Spawns **one OS process per agent**, each with its own event loop, `httpx` client, and socket
stack, released together by a process barrier. Returns the same result tuples as the async
runner.

> **Why one process per agent.** An earlier harness ran all 64 agents in a single asyncio
> event loop. Under load the *client* became event-loop-bound before the proxy did, so
> client-side latency was dominated by load-generator contention common to both baseline and
> QoS modes — and the QoS gain vanished end-to-end even though the proxy-side gain was real.
> One OS process per agent removes that artifact and matches real deployments where each
> client (IDE, desktop app, worker, CI) is a separate process. This is the measurement note
> behind the Phase-2 result; E4 uses `--multiprocess` and E7 uses the same pattern.

## Putting it together

A realistic contended run:

```bash
make pg-local            # Postgres :5433 (docs seeded, pool bounded by PG_POOL_MAX)
make api                 # API stub :8002 (concurrency C, queue K)
make server DATABASE_URL=postgresql://$USER@127.0.0.1:5433/mcpqos PG_POOL_MAX=8
make proxy               # :8000
# now drive mixed-tier load through the proxy (E4/E7 do this for you)
```

The bounded pool (`PG_POOL_MAX`) and the API concurrency (`API_CONCURRENCY`) are the two dials
that set where each backend's knee is — and therefore where the placement decision matters.
See [08 — Theory & Models](08-theory-and-models.md) for the knee math and
[09 — Configuration](09-configuration.md) for every dial.
