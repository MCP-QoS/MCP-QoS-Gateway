# MCP-QoS: Queue Placement Controller (QPC)

## Introduction
The **Queue Placement Controller (QPC)** capacity probe is the core active-learning mechanism of MCP-QoS. Grounded in the reality that a backend's effective capacity cannot be identified statically from a single saturated operating point, the QPC active probe sweeps the proxy's admission cap downwards to record a throughput table, identify the bottleneck knee, and track dynamic capacity shifts at runtime.

---

## Purpose
When a backendconnection pool or API rate-limiter saturates, the resource satisfies the utilization law degenerately:
$$c_{observed} = X \cdot S_{observed}$$
At this point, the service time ($S_{observed}$) includes queueing delays occurring *inside* the backend, inflating linearly. A monitoring agent looking only at throughput and service time cannot tell if the backend has 1 server running at 10 ms or 10 servers running at 100 ms. The QPC exists to resolve this unidentifiability by actively probing the system. By forcing queueing out of the backend and into the proxy, the probe discovers the exact boundary of lossless throughput (the throughput "knee").

---

## Explanation

### 1. The Probing State Machine
The QPC capacity identifier runs an independent state machine for each backend.

```mermaid
stateDiagram-v2
    [*] --> Idle : System Start
    
    Idle --> Down : Backend Saturated
    note right of Idle: Cap = Budget (32)
    
    Down --> Down : Probe Next Cap Grid Level<br/>(Wait for Dwell Streak)
    note right of Down: Cap = Cap / 4<br/>(e.g., 32 -> 8 -> 2 -> 1)
    
    Down --> Settled : Throughput Drop Detected (Pairwise comparison)<br/>or Floor Reached (Cap <= 1)
    note right of Settled: Settle at smallest lossless cap (prev)
    
    Settled --> Down : Capacity Shift Detected<br/>(Throughput deviates from anchor for 5 ticks)
    note right of Settled: Warm-start at 2x old cap
    
    Settled --> Idle : Backend Goes Unsaturated
    Down --> Idle : Backend Goes Unsaturated
```

---

### 2. The Probing Algorithm

#### Step-down Sweeping
When a backend becomes saturated, the probe transitions from `idle` to `down` and sweeps the admission cap downward using a division-by-4 cap grid:
$$\text{caps} = [32, 8, 2, 1]$$
At each cap level, the probe dwells for a set number of intervals (default: 3) to let throughput observations ($X(\text{cap})$) settle and filter out transient noise.

#### Pairwise Knee Detection
At each level, the probe compares the throughput at the current cap against the nearest recorded level above:
$$X(\text{current\_cap}) < \text{KNEE\_RATIO} \cdot X(\text{prev\_cap})$$
* **KNEE_RATIO**: Set to `0.65` by default to absorb $\pm 20\text{--}30\%$ workload ramp and mix noise.
* **Lossless Cap Identification**: If throughput drops below the $0.65$ threshold, the probe knows it has crossed the physical capacity knee. It transitions to `settled` and sets the cap to the step immediately above (the smallest cap that did not cause a throughput collapse).
* **Grid Floor**: If the cap reaches `1` without triggering a drop, the probe transitions to `settled` at cap `1` (representing a serialized queue).

---

### 3. Adaptation under capacity shifts
Once the probe enters the `settled` phase, it records the current throughput as a settled throughput anchor. It then monitors for backend shifts:
* **Deviation Detection**: If the observed throughput deviates from the anchor by more than `SHIFT_RATIO` (default: `0.40`), a shift counter is incremented.
* **Shift Confirmation**: If the deviation persists for `SHIFT_STREAK` consecutive intervals (default: `5`), the controller confirms a backend capacity shift.
* **Warm-Start Reset**: The probe clears its historical $X(\text{cap})$ table and triggers a re-probe. To avoid re-flooding the backend with a cold start (going back to 32), it warm-starts at:
  $$\text{warm\_cap} = \max(2, \min(\text{budget}, \text{old\_cap} \times 2))$$
  It then descends from the warm cap to converge quickly on the new limit without inflating tail latencies.

---

### 4. Persistence
To ensure that service restarts do not trigger a cold re-probe of the entire infrastructure, the QPC implements a state serialization engine:
* **Save Frequency**: Saves the active probe states and $X(\text{cap})$ tables to `~/.mcpqos/probe_state.json` every 5 intervals.
* **Expiration Threshold**: On startup, the controller checks the timestamp of the state file. If the file is less than `MAX_STATE_AGE` (default: 300 seconds), it restores the capacity parameters. If it is older, the state is discarded as stale.

---

### 5. Runtime States Summary
* **`idle`**: The backend is under-utilized. The admission gate is wide open (set to the budget cap of 32) to prevent any proxy-level queueing overhead.
* **`down`**: Active exploration is taking place. The probe controls the cap, sweeping it down and evaluating throughput drops.
* **`settled`**: Capacity has been identified. The cap is locked at the optimal threshold. The optimizer is unblocked to configure weights and policies, while the probe monitors for shifts.

---

### 6. Limitations
* **Continuous Saturation Requirement**: The probe requires a backend to remain saturated to gather exploration data. If the workload subsides and saturation drops, the probe immediately resets to the `idle` state.
* **Grid Granularity**: The division-by-4 sweep (`32 -> 8 -> 2 -> 1`) is designed for fast convergence, but it may undershoot the exact capacity by a small margin. For example, on a Postgres pool of `10`, the probe settles at `8` (a conservative, SLO-safe undershoot).

---

## Examples

### Persisted State Schema (`~/.mcpqos/probe_state.json`)
The controller serializes the probing histories to support warm-starting:

```json
{
  "ts": 1784673890.15,
  "probes": {
    "postgres": {
      "phase": "settled",
      "cap": 8,
      "settled_x": 42.1
    },
    "external_api": {
      "phase": "idle",
      "cap": 32,
      "settled_x": null
    }
  },
  "xput_by_cap": {
    "postgres": {
      "32": 43.2,
      "8": 42.1,
      "2": 11.4
    }
  }
}
```

---

## Notes
> [!IMPORTANT]
> The capacity probe is demand-agnostic. While arrival rate change-points (Z-score shifts) reset all probes to support new regimes, changes in backend execution speed (e.g. database query slows down) do *not* trigger resets. This prevents the controller from interpreting its own admission throttling as a backend structural change.

---

## Related Pages
* [Control Plane](Control-Plane.md) — The loop coordinating estimation and optimization.
* [Theory](Theory.md) — The mathematical proof of why capacity is unidentifiable.
* [Experiments](Experiments.md) — Performance metrics of QPC vs static configurations.

---

## Navigation Footer
[<- Previous Page: Control Plane](Control-Plane.md) | [Home](Home.md) | [Next Page: Theory](Theory.md)
