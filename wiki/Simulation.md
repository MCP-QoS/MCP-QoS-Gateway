# MCP-QoS: Simulation (Digital Twin)

## Introduction
The **discrete-event digital twin** of MCP-QoS is a high-fidelity simulator implemented using the `SimPy` framework. It replicates the entire request flow of the MCP-QoS proxy gateway and physical backends. By mapping agent behaviors, scheduling policies, and queue configurations, the simulator allows researchers to model workloads, sweep parameter regimes, and explore network scale characteristics beyond the limits of physical hardware.

---

## Purpose
Physical evaluation rigs are constrained by host processor cores, network socket limits, and localized Postgres server instances. It is impractical or costly to run physical experiments with thousands of concurrent agents or multiple federated backends on a single developer machine. The digital twin provides a calibrated SimPy engine that matches physical testbed measurements within a tight MAPE threshold ($\le 5.5\%$, Gate G5), giving it the validity to predict scale trends, multi-tenant isolation characteristics, and bottleneck migrations.

---

## Explanation

### 1. Simulation Architecture
The SimPy model (`simulator/des_model.py`) models the exact topological flow of the real MCP-QoS runtime:

```
 closed-loop agents ──▶ proxy WFQ admission gate ──▶ backend pool ──▶ (service) ──▶ think Z ──┐
    (per tier)              cap c_b, SFQ order          c_pool servers, mean S                 │
        ▲───────────────────────────────────────────────────────────────────────────────────┘
```

* **Closed-Loop Agent Processes**: Represent client agents of different tiers. Each agent runs in a continuous loop: selects a tool from its tier profile, issues the tool call request, blocks waiting for the return, and sleeps for the think time duration $Z$ before repeating.
* **WFQ Admission Gate**: Implemented as a custom `_WFQGate` resource per backend. It controls the admission cap $c_b$. If the number of requests currently executing on the backend is equal to $c_b$, arriving requests wait in a queue sorted by virtual start tags ($S$) following Start-time Fair Queueing rules.
* **Backend Pool**: Implemented as a plain SimPy resource representing the physical connection pool of size `c_pool`. Once a request passes the admission gate, it acquires a slot in the backend resource FIFO.
* **Service Time Execution**: Simulates backend processing. It models execution times using multiple probability distributions (e.g. `deterministic`, `exponential`, `normal`, or `lognormal`), parameterized by mean service time $S$ and coefficient of variation $CV$.

---

### 2. Virtual-Time Scheduling Fidelity
To ensure the simulator accurately models the real proxy's behavior, the virtual-time scheduler matches the implementation of `dataplane/scheduler.py` exactly:
* **Start-Tag Release Order**: Requests receive virtual tags using the tier's weight:
  $$S = \max(V(t), S_{prev\_tier})$$
  $$F = S + \frac{L}{w_{tier}}$$
* **VTime Correction**: To prevent a high-rate flood from erasing interactive priority, the virtual time $V(t)$ is advanced to the start-tag of the request currently entering service. This prevents the virtual-time tracking from shifting ahead and converting the scheduler into a standard FIFO queue.

---

### 3. Model Calibration Protocol
Before running large-scale simulation sweeps, the twin is calibrated to the physical rig using a two-level verification protocol:

#### Level 1: Engine Sanity Check
Compares the SimPy simulator against the exact analytical Mean Value Analysis (MVA) equations in a single-station exponential regime (where closed queueing equations are exact). This sanity check runs with no hardware stack:
* **MAPE Result**: **0.6%** (proving that the SimPy scheduling logic matches the theoretical MVA physics under exponential service times).

#### Level 2: Physical Testbed Calibration (Gate G5)
1. **Service Estimation**: Measure the average service time ($S$) and coefficient of variation ($CV$) on a physical run with a single agent ($N=1$) under zero contention.
2. **Held-out Prediction**: Run the SimPy simulator using the estimated $S$ and $CV$ values across a sweep of agent counts ($N = 1 \dots 64$) under saturating conditions. Compare predicted response times ($R(N)$) against the physical testbed measurements.
3. **MAPE Target**: The simulator must match physical measurements within a Mean Absolute Percentage Error (MAPE) of $\le 20\%$.
   * **Observed Result**: **5.5% MAPE** on the light query sweep (Gate G5 PASS).

---

### 4. Large-Scale sweeps
Once validated, the simulator is used to run sweeps (`simulator/sweeps.py`) that extrapolate systems behaviors:

#### Multi-Agent Scale Sweep (50 to 2000 Agents)
Evaluates if interactive isolation holds under high-scale concurrency:
* **QoS Protection**: Interactive $p99$ remains stable at $\approx 43\text{ ms}$ with $100\%$ SLO compliance across the entire sweep up to 2000 agents.
* **Baseline Collapse**: Without QoS (FIFO), interactive compliance collapses to $40\%$ under 1000+ agents.

#### Federated Bottleneck Migration Sweep
Evaluates how the bottleneck shifts as workload composition changes:
* **Observations**: Under a db-heavy workload, the queue forms at the database admission gate. As an API-heavy tenant scales up, the dominant queue length migrates to the API gateway, validating the multi-backend knee behavior.

#### Noisy-Neighbor Isolation Sweep
Analyzes if a malicious or flooded tenant can impact a victim tenant's interactive SLO:
* **Result**: Injecting a background flood of up to 1000 agents results in interactive latency remaining stable at $42\text{ ms}$ with $100\%$ compliance, proving tenant isolation.

---

## Examples

### Running Simulator Validation (Gate G5)
To execute the engine sanity checks and physical testbed validations:
```bash
make e8
```

### Running Scale Sweeps
To run the large-scale scale, federation, and isolation sweeps and write results to `results/simulation/sim_*.csv`:
```bash
python -m simulator.sweeps all
```

---

## Notes
> [!IMPORTANT]
> **Linear Degradation Limitation**: The SimPy model uses a constant service time distribution ($S$) fitted at $N=1$. Under extremely heavy physical database aggregates, physical disks and locks exhibit super-linear latency degradation under saturation. In such extreme scenarios, the simulator may slightly under-predict physical response times, which is a documented limitation of the constant-service model.

---

## Related Pages
* [Theory](Theory.md) — Analytical equations validated by the simulator.
* [Experiments](Experiments.md) — Running G5 and sim validation sweeps.
* [Performance](Performance.md) — Comparing simulator speed vs physical execution.

---

## Navigation Footer
[<- Previous Page: Backends](Backends.md) | [Home](Home.md) | [Next Page: Performance](Performance.md)
