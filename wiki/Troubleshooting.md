# MCP-QoS: Troubleshooting & Diagnostics

## Introduction
This page provides guide details to diagnose and resolve runtime errors, performance bottlenecks, and configuration discrepancies within the MCP-QoS gateway, QPC control loop, and database backends.

---

## Purpose
Operating a distributed, closed-loop telemetry and optimization gateway involves coordinating asynchronous components (proxy, controller, multiple backends, and agent clients). When queries slow down, connection pools saturate, or the controller loops fail, operators must be able to isolate the failing stage and deploy corrections without losing trace histories or violating active SLOs.

---

## Explanation

### 1. Diagnostic Commands

#### The Doctor Diagnostics
Before diving into complex logs, run the system doctor subcommand to check dependencies, Python paths, and port statuses:
```bash
mcpqos doctor
```
If a dependency is missing, rebuild the virtual environment using:
```bash
make venv
```

#### Verification Testing
Ensure the core logic of the scheduler, estimator, and classifier is operational by running the test suite:
```bash
make test
```
*(This triggers `pytest` to run the 173 unit tests housed in `tests/`).*

---

### 2. Common Runtime Issues

#### Issue A: Backend Postgres Connection Pool Unavailable
* **Symptom**: The reference server starts, but database-dependent tool calls fail, or the server logs:
  `Postgres DB unavailable, using simulated latency.`
* **Diagnostic**: Check if PostgreSQL is running on host port `5433`:
  ```bash
  pg_isready -h 127.0.0.1 -p 5433
  ```
* **Resolution**:
  * If using Docker, ensure the container is up:
    ```bash
    make pg
    ```
  * If running locally, check the local cluster path `.localpg/` and spin it up:
    ```bash
    make pg-local
    ```
  * Verify the DSN variable:
    ```bash
    echo $DATABASE_URL
    # Should yield: postgresql://postgres:mcpqos@127.0.0.1:5433/mcpqos
    ```

#### Issue B: QPC Controller fails to detect the capacity "Knee"
* **Symptom**: The capacity probe remains in the `idle` or `down` phase forever, or settled caps settle at the budget cap (`32`) despite active database pool limits of `8`.
* **Diagnostic**:
  * Look at the database query timings: if the service times are extremely fast ($\le 5\text{ ms}$), the database does not accumulate a queue before the client's event loop bottlenecks.
  * Check `/control/state` to verify if the `saturated` flag is rising for `postgres`. Probing only triggers when saturation is detected.
* **Resolution**:
  * Increase the database aggregation complexity to reflect realistic workloads:
    ```bash
    export DB_COMPLEX_FACTOR=8
    ```
  * Ensure the load generator is running with the `--multiprocess` flag to drive concurrent query volume.

#### Issue C: Controller decision loop oscillates
* **Symptom**: The controller changes admission caps or scheduler weights back and forth every interval, causing transient queue spikes.
* **Diagnostic**: Review the log file (default: `results/scratch/qpc_log.jsonl`) to check if the objective improvement gain margin between intervals is tiny.
* **Resolution**:
  * Increase the hysteresis threshold $\epsilon$ to ignore minor objective variances:
    ```bash
    # Run the controller with a larger epsilon (e.g. 0.10)
    mcpqos serve --epsilon 0.10
    ```
  * Increase the dwell time (`--dwell 5`) to force the controller to hold configurations longer before planning modifications.

#### Issue D: Proxy Overhead exceeds 5 ms Gate limits
* **Symptom**: `mcpqos doctor` or `make smoke` fails Gate G2, indicating high proxy overhead.
* **Diagnostic**: Review proxy logs to see if token-bucket limits or classification databases are taking time to resolve.
* **Resolution**:
  * Disable token-bucket policing (`TOKEN_BUCKET_ENABLED=0`) to isolate the WFQ scheduler.
  * Check for network loopback interface latency. Ensure target servers are referenced using `127.0.0.1` rather than `localhost` to bypass slow DNS checks.

---

## Examples

### Checking Telemetry Telemetry
If the QPC controller fails to connect or aggregates empty data, fetch telemetry manually using `curl`:
```bash
curl http://127.0.0.1:8010/control/state
```
Ensure the returned JSON lists the target backends (`postgres`, `fs`, `external_api`) and does not yield empty lists for `per_tier` latency measurements.

---

## Notes
> [!IMPORTANT]
> **Telemetric State Reset**: If you modify Postgres pool configurations (`PG_POOL_MAX`) or API rate limits at runtime, you must reset the QPC controller process or execute a change-point (such as spawning a flood of interactive load) to force the estimator to drop stale $X(\text{cap})$ records and re-probe capacity limits.

---

## Related Pages
* [CLI Reference](CLI-Reference.md) — Diagnostic flags.
* [Deployment](Deployment.md) — Checking container statuses.
* [Performance](Performance.md) — Baseline timings.

---

## Navigation Footer
[<- Previous Page: Performance](Performance.md) | [Home](Home.md) | [Next Page: Developer Guide](Developer-Guide.md)
