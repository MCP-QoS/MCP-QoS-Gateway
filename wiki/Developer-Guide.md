# MCP-QoS: Developer Guide

## Introduction
MCP-QoS is a modular research framework built using Python 3.11+ and React 18 / TypeScript. This guide defines the repository coding style, provides step-by-step instructions to implement new backends, custom experiments, or visual plots, and outlines test execution rules to prevent regression errors.

---

## Purpose
Establishing a consistent, standardized set of development patterns is essential to maintain code hygiene, ensure thread-safety, and prevent latency measurement contamination. Because MCP-QoS measures system performance down to nanoseconds and uses automated script gates to evaluate research quality, all additions must align with established patterns.

---

## Explanation

### 1. Repository Structure Overview
A developer should navigate the repository using the following module organization:
* `dataplane/`: Request path logic. Code here must stay lightweight, async-native, and free from any controller optimization logic.
* `control/`: Decision logic. Houses the estimator, MVA model solver, optimization logic, and QPC loop.
* `trust/`: Security scanner, attestation registries, and poisoning detection.
* `simulator/`: SimPy-based discrete-event digital twin.
* `experiments/`: Experiment scripts (E1 to E15 harnesses).
* `analysis/`: Plotting and statistical computation.
* `tests/`: Automated test suite containing 173 unit tests.

---

### 2. Coding Style Conventions
* **Asynchronous Primitives**: Use `async`/`await` for all IO-bound data plane routines (FastAPI endpoints, client requests, database pools).
* **Process Separation**: Heavy client load generators must run as separate OS processes (`multiprocessing` or subprocesses) to prevent client event-loop starvation from polluting proxy latency measurements.
* **Standard Library Priority**: CLI wrappers (`cli/main.py`) should rely on Python standard libraries to remain lightweight.
* **Typing**: Use static Python typing declarations (`from __future__ import annotations` and PEP 604 union types) across all new files.

---

### 3. Adding a New Backend
To register a new bounded resource type in the gateway:

#### Step A: Define the Backend ID
Add a new identifier to the system in the configuration tables (e.g. `my_new_backend`).

#### Step B: Map Tools in the Classifier
Add a tool-to-backend translation pattern inside `dataplane/classifier.py`:
```python
# Add your custom tools mapping:
MY_TOOLS_MAP = {
    "my_tool_action": ("READ", "S", "my_new_backend"),
    "my_tool_modify": ("WRITE", "M", "my_new_backend"),
}
```

#### Step C: Configure Default Gate Capacity
Add default capacities in `dataplane/scheduler.py` and register the matching environment variable `QOS_CAP_MY_NEW_BACKEND` inside `docs/09-configuration.md`.

#### Step D: Update the Lab node layouts
Add the new backend node in the React UI layout within `lab/web/src/types/topology.ts` so the digital twin visually renders the connection packets.

---

### 4. Adding a New Experiment
To implement an automated performance check:
1. Create a new runner script `experiments/e16_custom_harness.py`.
2. Inherit client behaviors from the load generator profile database (`load_generator/profiles.py`).
3. Set the experiment to output metadata as JSON files (`results/e16/e16_results.meta.json`) and raw telemetry as CSV tables.
4. Add a shell driver under `scripts/run_e16.sh` and register the script target inside `Makefile`:
   ```makefile
   e16:
       bash scripts/run_e16.sh
   ```
5. Register the benchmark subcommand inside `cli/main.py` under the `BENCHMARKS` directory.

---

### 5. Adding Figure Plots
To draw new data figures for papers:
1. Write a plotting helper method in `analysis/figures.py`.
2. Parse raw logs using the non-parametric statistic libraries (`analysis/stats.py`).
3. Output compliant vector formats:
   ```python
   # Save publication-ready plots under results/figures/
   plt.savefig("results/figures/f16_custom.pdf", bbox_inches="tight")
   ```

---

### 6. Executing Tests
Validate that your changes do not break existing classifier routing, scheduling virtual times, or optimizer calculations before submitting:
```bash
# Execute pytest unit test suite
make test
```

---

## Examples

### Custom Classifier Tool Mapping Example
To add custom classification logic that routes tools based on execution parameters:

```python
# dataplane/classifier.py mapping extension
def custom_classify(method: str, params: dict) -> tuple[str, str, str]:
    if method == "run_sql":
        # Check argument to separate S (small count) from L (large joins)
        sql = params.get("sql", "").lower()
        if "join" in sql or "group by" in sql:
            return "postgres", "L", "READ"
        return "postgres", "M", "READ"
    return "unknown", "S", "READ"
```

---

## Notes
> [!WARNING]
> Keep the proxy processing path isolated. Under no circumstances should `dataplane/` import files from `control/`. The data plane must remain stateless and act strictly as an actuator, modifying caps and weights only when instructed via `/control/config`.

---

## Related Pages
* [Contributing](Contributing.md) — Branch workflows and pull request rules.
* [Troubleshooting](Troubleshooting.md) — Diagnostic test commands.
* [Architecture](Architecture.md) — Directory details.

---

## Navigation Footer
[<- Previous Page: Troubleshooting](Troubleshooting.md) | [Home](Home.md) | [Next Page: Contributing](Contributing.md)
