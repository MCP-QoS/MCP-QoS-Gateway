# MCP-QoS: Theory & Models

## Introduction
The performance enforcement and capacity identification features of MCP-QoS are built on a formal foundation of closed queueing network theory and mathematical optimization. This page details the Mean Value Analysis (MVA) queueing models, the contention-migration knee formula, the optimization objective function, and the convergence propositions that dictate the controller's behavior.

---

## Purpose
An analytical model allows the controller to predict how latency and SLO compliance will behave under different admission caps and scheduling weights *before* applying them. Without a formal model, the controller would have to rely on trial-and-error changes, causing oscillations and SLO failures. The mathematical models documented here provide a fast, O(N) evaluation framework that can run in real-time within the 1 Hz control loop.

---

## Explanation

### 1. The Queueing-Network Model (MVA)
Because AI agents are closed-loop (they issue a tool call, wait for the response, and then "think" before issuing the next call), the offered load is bounded by the agent population $N$. The system is modeled as a single-class **closed queueing network** with:
* One **Delay Center**: Think time $Z$ (client agent processing time + think time).
* One **Load-Dependent Queue (Backend)**: Bounded multi-server queue with $c$ parallel servers representing the database pool or API concurrency ceiling. The service rate with $j$ active requests is:
  $$\mu(j) = \frac{\min(j, c)}{S}$$
  where $S$ is the mean service time.

#### Exact Load-Dependent Mean Value Analysis (Reiser–Lavenberg)
The system calculates waiting times by iterating through populations $p = 1 \dots N$ while maintaining the queue-length probability distribution $P_p(j)$:

1. **Mean Response Time** at population $p$:
   $$R(p) = \sum_{j=1}^{p} \frac{j}{\mu(j)} \cdot P_{prev}(j-1)$$
2. **System Throughput** (via Little's Law):
   $$X(p) = \frac{p}{Z + R(p)}$$
3. **Queue Length Distribution Update**:
   $$P_{new}(j) = \frac{X(p)}{\mu(j)} \cdot P_{prev}(j-1) \quad \text{for } j \ge 1$$
   $$P_{new}(0) = 1 - \sum_{j=1}^{p} P_{new}(j)$$
4. **Server Utilization**:
   $$U = \frac{X \cdot S}{c}$$

#### Multi-Class MVA Extension
For $K$ priority tiers with heterogeneous service demands ($S_{\pi, b}$) and think times ($Z_{\pi}$), the system implements an iterative multi-class MVA.
* **Uniform Demands**: If service demands are uniform across classes, the multi-class model collapses to the single-class fast path.
* **Non-Uniform Demands**: The system uses a fixed-point iterative MVA. Due to the small number of tiers ($K=3$), this iterative process converges to a stable solution in fewer than 10 iterations.

---

### 2. The Contention-Migration Knee
The bottleneck threshold of the closed network is represented by the **knee** ($N^*$):
$$N^* = c \cdot \left(1 + \frac{Z}{S}\right)$$
* **Below $N^*$**: Response time remains relatively flat and close to the raw execution time $S$ because connection slots are readily available.
* **Above $N^*$**: Connection slots are fully saturated, and requests queue up. Response times scale linearly with agent population $N$.

The term **contention-migration** refers to this transition: as the number of MCP servers $K$ scales up over a fixed backend database pool of size $c$, queueing contention migrates from the stateless MCP proxy layers into the opaque backend queue.

---

### 3. Problem Formulation & Optimization Objective
The controller's objective is to select the policy configuration $x = (e_{MCP}, w_{\pi})$ that maximizes value-weighted session-SLO compliance ($J$):
$$\max_{x} \quad J(x) = \sum_{\pi} v_{\pi} \cdot \beta_{\pi}(x)$$
subject to:
$$c_b \le \hat{c}_b$$
where:
* $e_{MCP}$ is the boolean QoS enforcement flag.
* $w_{\pi}$ is the scheduler weight vector.
* $v_{\pi}$ is the value assigned to each tier (Interactive = 1.0, Batch = 0.6, Background = 0.2).
* $\beta_{\pi}$ is the sigmoid margin function:
  $$\beta_{\pi} = \frac{1}{1 + e^{-k(SLO_{target} - p99_{predicted})}}$$
* $c_b$ is the active admission cap set for backend $b$.
* $\hat{c}_b$ is the backend capacity limit identified by the probe.

---

### 4. Convergence and Stability Propositions

#### Proposition 1 (Probing Convergence)
*Under a saturated workload with a work-conserving backend, the capacity probe settles at the true capacity $c^*$ in at most:*
$$O\left(D \cdot \log\left(\frac{C_{budget}}{c^*}\right)\right) \text{ steps}$$
where $D$ is the dwell time per cap level, and $C_{budget}$ is the maximum budget cap (default: 32). This is guaranteed because the cap grid is traversed logarithmically (halving at each step) and stabilizes as soon as a throughput collapse is observed.

---

### 5. Tail Predictor
Because MVA calculates mean queuing delays but SLOs are defined on p99 tails, the controller implements a dynamic tail predictor:
$$p99_{\pi} = \text{tail\_ratio}_{\pi} \cdot \text{mean}_{\pi}$$
where $\text{tail\_ratio}_{\pi}$ is estimated online using a rolling telemetry window:
$$\text{tail\_ratio}_{\pi} = \frac{p99_{measured}}{mean_{measured}}$$
The tail ratio is clamped to $[1.5, 6]$ to absorb outliers and filter out measurement noise.

---

### 6. Assumptions and Threat Model

#### Mathematical Assumptions
1. **Poisson Arrivals**: Arrivals from client think loops are assumed to be memoryless at scale.
2. **Work-Conserving Servers**: The backend does not drop queries or idle when requests are waiting in the queue.
3. **Stationary Service Times**: Query execution times are assumed to remain constant across minor changes in load.

#### Threat Model
The safety and trust layer (`trust/`) protects against several security threats:
* **Tool Poisoning**: A compromised server advertising malicious tool schemas (e.g. command injections) to hijack execution.
* **Rug-Pulling**: A server dynamically changing its tool parameters after initial connection to bypass reviews.
* **Denial of Service**: Low-priority background agents flooding the queue to starve interactive developers (mitigated by SFQ scheduling).

---

## Examples

### Using the MVA Model in Python
You can import and run the queueing network solver to inspect predicted response times:

```python
from control.qnetwork_model import predict

# Solve for: N=16 agents, pool=4, service_time=40ms, think_time=0ms
response_ms, throughput_rps, utilization = predict(n=16, c=4, s=40.0, z=0.0)

print(f"Predicted Latency: {response_ms:.2f} ms")
print(f"Predicted Throughput: {throughput_rps:.2f} rps")
print(f"Backend Utilization: {utilization * 100:.1f}%")
```

---

## Notes
> [!NOTE]
> Under low saturation levels (where the backend queue is empty), the constant-service-time assumption ($S = R(1)$) may slightly over-predict latency due to database connection caching. The model is tuned to prioritize accuracy in high-saturation states, which is when QPC must make scheduling decisions.

---

## Related Pages
* [Control Plane](Control-Plane.md) — The control loop that executes these equations.
* [Queue Placement Controller](Queue-Placement-Controller.md) — Probing mechanics.
* [Experiments](Experiments.md) — Empirical validation of the model.

---

## Navigation Footer
[<- Previous Page: Queue Placement Controller](Queue-Placement-Controller.md) | [Home](Home.md) | [Next Page: Experiments](Experiments.md)
