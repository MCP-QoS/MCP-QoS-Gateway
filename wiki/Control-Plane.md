# MCP-QoS: Control Plane

## Introduction
The control plane of MCP-QoS operates as the closed-loop decision engine ("the brain"). Running as an independent background daemon, it polls high-resolution telemetry from the data plane, updates parameter estimators, probes backend capacity limits, evaluates queueing network models, optimizes SLO-attainment objectives, and actuates QoS policies.

---

## Purpose
While the data plane is designed to execute scheduling policies at nanosecond speeds, it does not have the context to decide *what* those policies should be. Hardcoded scheduler weights and static admission caps fail under variable agent workloads, dynamic connection pool sizing, and rate-limit changes. The control plane exists to adaptively configure the data plane in real-time, holding target Service Level Objectives (SLOs) without manual administration.

---

## Explanation

### 1. The Controller Loop
The controller runs a Receding Horizon optimization loop at a configured interval (default: $1.0\text{ s}$). The sequence is:
1. **Observe**: Retrieve rolling telemetry metrics from the proxy via `GET /control/state`.
2. **Estimate**: Pass telemetry to the estimator to compute smoothed arrival rates, service times, tail ratios, and saturation flags.
3. **Probe**: Advance the active-probing state machine for each backend to update the capacity estimate table.
4. **Optimize**: Run Mean Value Analysis (MVA) and search the policy lattice to identify the weights and enforcement flag that maximize SLO compliance.
5. **Actuate**: Push the chosen configuration to the proxy using `POST /control/config`.

```
  Observe (GET /control/state)
       │
       ▼
  Estimate (Estimator.update())
       │
       ├──────────────────────────────┐
       ▼                              ▼
  Capacity Probe (_Probe.step())  Queueing Model (MVA prediction)
       │                              │
       └──────────────┬───────────────┘
                      ▼
               Optimizer (solve())
                      │
                      ▼
               Actuate (POST /control/config)
```

---

### 2. The Online Estimator
The estimator (`control/estimator.py`) processes raw telemetry samples using Exponentially Weighted Moving Averages (EWMA). Key metrics estimated include:
* **Arrival Rate ($\lambda_\pi$)**: The smoothed frequency of incoming calls per tier.
* **Peak Demand**: A slow-decay peak tracking rate. If a low-priority tier is starved by admission caps, its observed rate falls. Peak demand prevents the optimizer from assuming the tier is satisfied and releasing the cap.
* **Tail Ratio**: Calculated as $p99 / mean$ and bounded to $[1.5, 6]$. This scaling factor converts predicted mean queuing delays into tail latency predictions.
* **Service Time ($S_b$)**: True execution time on the backend, measured using low-quantile execution times to filter out queueing delays occurring inside the backend.
* **Saturation Flag**: A sticky boolean flag indicating database/API queue accumulation. It rises instantly under backpressure and decays slowly to prevent controller oscillation.

---

### 3. Queueing-Network Model (MVA)
The queueing model (`control/qnetwork_model.py`) models the agent tool-serving infrastructure as a closed queueing network. The model consists of:
* **Think Centers**: Bounded by the number of concurrent agents $N$ and their think time $Z$.
* **Service Centers**: Bounded by backend servers (connection pools) of capacity $c$ and service time $S$.

Using exact **load-dependent Mean Value Analysis (MVA)** (Reiser–Lavenberg), the model calculates response time $R(N)$ and throughput $X(N)$. The system identifies the **contention-migration knee** $N^*$:
$$N^* = c \cdot \left(1 + \frac{Z}{S}\right)$$
This represents the agent population threshold above which queueing migrates from the proxy to the backend, causing latency to spike. The MVA model is validated to a Mean Absolute Percentage Error (MAPE) of $\le 7.4\%$ (Gate G3).

---

### 4. Optimization Objective
The optimizer (`control/optimizer.py`) evaluates candidate configurations by maximizing the objective function $J$:
$$J = \sum_{\pi} v_{\pi} \cdot \beta_{\pi}$$
where:
* $v_{\pi}$ is the tier value (Interactive = 1.0, Batch = 0.6, Background = 0.2).
* $\beta_{\pi}$ is the predicted SLO compliance, calculated as a sigmoid margin function:
  $$\beta_{\pi} = \frac{1}{1 + e^{-k(SLO_{target} - p99_{predicted})}}$$
  This smooth sigmoid makes the objective differentiable and sensitive to minor improvements near the SLO threshold.

---

### 5. Policy Selection (Lattice Search)
The optimizer evaluates the cross-product of:
* QoS Enforcement: `[Enabled, Disabled (FIFO)]`
* Weight Configurations: Allocating weights proportionally to tier values.
* Capacity Caps: Fixed at the probed capacity cap $c_b$.
The optimizer evaluates these candidate placements against the queueing model predictions. The entire search space contains only a few hundred candidates and resolves in $< 1\text{ ms}$.

---

### 6. Adaptation & Change-Point Detection
To handle distribution shifts (such as a sudden flood of interactive agents), the estimator runs a z-score change-point detector on the arrival rate. If a shift is detected:
* The regime-change flag is raised.
* The controller's minimum dwell timer is bypassed.
* A new QoS configuration is actuated immediately.
* **Exploration Reset**: The controller clears its historical capacity tables to re-probe backend limits.
* **Demand-Only Safety**: Change-point checks only monitor arrival rates. Service times are excluded from change-points because they inflate under controller capping; triggering resets on service time shifts would cause endless loop resets.

---

### 7. Stability Discipline
To prevent control loop oscillation and ensure stable runtime behavior, QPC enforces:
* **Hysteresis**: The controller only changes the active policy if the predicted objective improvement exceeds $\epsilon = 0.05$.
* **Minimum Dwell**: Caps and weights must remain active for at least `dwell` intervals (default: 3) before they are modified, unless a change-point occurs.
* **Persistent Warm Starts**: To prevent the probe from rebuilding its throughput table from scratch after service restarts, the QPC saves its state to `~/.mcpqos/probe_state.json` every 5 intervals. It reloads this state if the file is less than 5 minutes old.
* **Safe Fallback**: If the proxy is unreachable for more than 5 intervals, the controller re-applies the last-known-good static policy and raises alerts.

---

## Examples

### Running the QPC Controller
Start the control plane background loop pointing to the proxy gateway:

```bash
python -m control.qpc_controller \
  --proxy http://127.0.0.1:8010 \
  --interval 1.0 \
  --epsilon 0.05 \
  --dwell 3 \
  --budget-cap 32 \
  --log results/qpc_decisions.jsonl
```

### Sample Decision Log Entry (`results/qpc_decisions.jsonl`)
The controller logs its states and choices at each interval:

```json
{
  "timestamp": "2026-07-21T20:38:00Z",
  "active_caps": {"postgres": 8, "external_api": 8},
  "estimator": {
    "arrival_rates": {"interactive": 12.1, "batch": 5.4},
    "saturated_backends": ["postgres"]
  },
  "probe_states": {"postgres": "settled", "external_api": "idle"},
  "objective_scores": {"current": 1.74, "proposed": 1.74},
  "action_taken": "none_dwell_active"
}
```

---

## Notes
> [!WARNING]
> While probing is active, the optimizer freezes placement calculations to prevent transient throughput measurements from skewing policy choices. Once the probe reaches the `settled` state, the optimizer resumes normal evaluations.

---

## Related Pages
* [Data Plane](Data-Plane.md) — The scheduling and admission gates.
* [Queue Placement Controller](Queue-Placement-Controller.md) — Probing states and capacity discovery.
* [Theory](Theory.md) — MVA queueing math and formulation.

---

## Navigation Footer
[<- Previous Page: Data Plane](Data-Plane.md) | [Home](Home.md) | [Next Page: Queue Placement Controller](Queue-Placement-Controller.md)
