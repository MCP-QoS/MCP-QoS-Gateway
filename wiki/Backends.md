# MCP-QoS: Backends & Workload

## Introduction
The MCP-QoS framework isolates request streams based on the specific physical resources they consume. This page documents the three backend types integrated into the framework—Filesystem, PostgreSQL, and HTTP API—along with the workload profiles and multi-process load generators that drive system contention.

---

## Purpose
Evaluating QoS scheduling policies requires real, physical resource bottlenecks rather than simulated sleep timers. AI agents execute different types of work: some read files locally, others run complex aggregation queries on databases, and others call external APIs. By modeling and seeding these distinct backends, MCP-QoS generates genuine connection-pool exhaustion, lock queueing, and rate-limit drops.

---

## Explanation

### 1. Filesystem Backend
* **Tool Name**: `file_read` / `list_directory`.
* **Execution Characteristics**: Represents local disk access. Filesystem operations are fast and highly concurrent, bounded primarily by the OS page cache and file system locks.
* **Proxy Configuration**: Modeled with a large default capacity cap of `64` concurrent operations.
* **Contention Profile**: Rarely acts as the bottleneck in local tests, allowing the controller to evaluate how the scheduler handles un-congested backends alongside saturated databases.

---

### 2. PostgreSQL Backend
* **Tool Names**: `db_query_simple` (point lookup count), `db_query_complex` (heavy aggregate scans), and `write_record` (insert logs).
* **Connection Pooling Contention**: The reference server manages database connectivity using an `asyncpg` connection pool with a hard limit of `PG_POOL_MAX` (default: 8 or 10). If requests exceed the limit, they block awaiting a connection slot:
  ```python
  # Requests block synchronously inside the server on pool acquire
  async with pool.acquire() as conn:
      await conn.execute(...)
  ```
* **Docs Table (Aggregation Work)**: The database is seeded with a `docs` table containing **50,000 rows** across 200 topics. Complex queries execute aggregations (e.g. `GROUP BY score`) to drive actual database CPU utilization.
* **DB_COMPLEX_FACTOR**: To prevent modern Postgres from resolving aggregates too quickly ($\approx 5\text{ ms}$), the variable `DB_COMPLEX_FACTOR` (default: 8) forces the database to scan the table multiple times, yielding a realistic $40\text{ ms}$ query duration.
* **Events Table (Write Effect)**: Serves as the target for `write_record` operations, logging agent actions.

---

### 3. HTTP API Stub Backend
* **Tool Name**: `slow_api`.
* **Rate Limiting Model**: Implements a simulated rate-limited external HTTP service running on port `8002` (`backends/api_stub/server.py`). It is modeled as an **M/M/c/K** queueing system:
  * **In-flight Limit ($C$)**: Controlled by `API_CONCURRENCY` (default: 8).
  * **Queue Size ($K$)**: Controlled by `API_QUEUE_MAX` (default: 64). If the queue is exceeded, it returns **HTTP 429 Too Many Requests**.
  * **Service Time**: Normally distributed with a mean of $80\text{ ms}$ and standard deviation of $20\text{ ms}$.
* **Shift Actuator**: Exposes an administrative endpoint (`POST /admin/concurrency`) to resize $C$ dynamically, which is used to inject capacity shifts in E9.

---

### 4. Workload Tier Profiles
To evaluate scheduling fairness, clients are categorized into three profiles:

| Profile Tier | Session Calls | Inter-Call Think Time | Tool Mix | Priority Value |
|---|---|---|---|---|
| **Interactive** | 10 | $500\text{ ms}$ (Developer in-loop) | `file_read` 40%, `db_query_simple` 40%, `db_query_complex` 20% | `1.0` |
| **Batch** | 50 | $10\text{ ms}$ (Code refactoring loop) | `db_query_simple` 50%, `db_query_complex` 30%, `write_record` 20% | `0.6` |
| **Background** | 100 | $5\text{ ms}$ (Web/Repo crawling daemon) | `slow_api` 50%, `db_query_simple` 50% | `0.2` |

---

### 5. Multi-Process Load Generation
To drive these workloads, MCP-QoS uses two generator utilities:
1. **Async Runner (`runner.py`)**: Runs all concurrent client agents in a single Python asyncio event loop. Suitable for single-tier sweeps (E1).
2. **Multi-Process Runner (`mp_runner.py`)**: Spawns **one OS process per agent**, each with its own connection socket stack, releasing them simultaneously via a process barrier.
   * **Why it is required**: Under high agent counts, a single asyncio event loop is CPU-bottlenecked by client-side JSON serialization and HTTP parsing. This client-side delay conceals the gateway's scheduling gains. Spawning individual OS processes removes this client-side bottleneck, reflecting real-world distributed deployments.

---

## Examples

### Seeding PostgreSQL Backend
You can launch and seed the local PostgreSQL cluster using make targets:
```bash
# Deploys PG on port 5433 and imports schema.sql with 50,000 seeded rows
make pg-local
```

### Running the API Stub Server
To start the rate-limited HTTP stub in standalone mode:
```bash
# Starts API stub on port 8002 with concurrency limit of 6
API_CONCURRENCY=6 make api
```

---

## Notes
> [!IMPORTANT]
> The database schemas and API stubs are stateless across runs. To prevent test contamination, experiment drivers automatically truncate tables, drop connections, and restart the backend daemons prior to initiating measurements.

---

## Related Pages
* [Deployment](Deployment.md) — Running backend instances in containerized grids.
* [Data Plane](Data-Plane.md) — How the gateway routes calls to these backends.
* [Theory](Theory.md) — Theoretical queueing equations for backends.

---

## Navigation Footer
[<- Previous Page: Deployment](Deployment.md) | [Home](Home.md) | [Next Page: Simulation](Simulation.md)
