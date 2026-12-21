# MCP-QoS: Unified Manuscript Specification & Execution Blueprint

**Master Working Title:**
> **MCP-QoS: Online Concurrency Control and Semantic Backpressure for Interactive Multi-Agent MCP Tool Serving**

**Target Venues:** IEEE Access / IEEE Transactions on Services Computing / ACM Transactions on Computer Systems (TOCS).

---

## 1. Central Thesis & Research Hypotheses

### The Core Idea
> Protect interactive latency in multi-agent MCP tool serving by coordinating infrastructure-side capacity estimation with agent-side congestion feedback.

Tool serving in agentic ecosystems contains **two coupled feedback loops**:
1. **Infrastructure Loop:** MCP-QoS estimates a safe operating concurrency limit ($\hat{c}^{\mathrm{adm}}$) and manages admission/scheduling into constrained backends (connection pools, rate-limited APIs).
2. **Agent Behavioral Loop:** Semantic backpressure communicates congestion state to LLM agents, influencing whether they proceed, wait, switch tools, or retry.
3. **Coupled System Dynamic:** Agent behavioral reactions alter the arrival pattern and contention level of the very workload that the infrastructure controller is attempting to stabilize.

```
                      ┌────────────────────────────────────────┐
                      │            LLM Agent Planners          │
                      │  (Decide: Proceed, Wait, Switch, Retry) │
                      └──────────────────┬─────────────────────┘
                             Offered Tool│ ▲ Semantic
                                    Calls│ │ Congestion Hints
                                         ▼ │ (Wait estimate ŵ)
                      ┌────────────────────────────────────────┐
                      │          MCP-QoS Gateway Proxy         │
                      │   [Start-Time Fair Queueing (SFQ)]     │
                      └──────────────────┬─────────────────────┘
                             Admitted    │ ▲ Telemetry
                             Requests    │ │ (Throughput X, Latency L)
                                         ▼ │
 ┌───────────────────────────────────────┴─┴────────────────────────────────────────┐
 │   QPC Controller Loop: Active Probing -> Safe Operating Concurrency Limit ĉ_adm  │
 └───────────────────────────────────────┬─▲────────────────────────────────────────┘
                                         ▼ │
                      ┌────────────────────────────────────────┐
                      │        Bounded Shared Backends         │
                      │  (Postgres Connection Pool, API Cap)   │
                      └────────────────────────────────────────┘
```

### Central Research Question
> **How can online backend concurrency control and agent-interpretable congestion feedback work together to protect interactive latency without sacrificing useful task completion or creating additional congestion?**

### Central Hypothesis to Test
> **The effectiveness of backend congestion control depends not only on the concurrency limit, but also on how agents respond to congestion information. The interaction between the infrastructure controller and agent responses may improve or degrade end-to-end service quality.**

---

## 2. Four Driving Research Questions

| RQ | Research Question | Primary Estimands & Evidence Required | Status in Codebase |
|---|---|---|---|
| **RQ1: Infrastructure Control** | How effectively does QPC select an appropriate safe operating concurrency compared with static and adaptive baselines? | Capacity-estimation margin, adaptation time, interactive p99 latency, SLO compliance ($\le 150\,\text{ms}$), useful throughput under stationary and shifting capacity regimes. | **Complete:** Evaluated on real Postgres pool ($C=10 \to 8$), rate-limited API ($C=16$), and simulated twin. Matches tuned static caps under matched operating points, prevents tail collapse under pool down-sizing, and out-adapts reactive gradient limiters. |
| **RQ2: Agent Behavioral Response** | How do agents change their decisions in response to latency-only versus explicit congestion feedback? | Action distribution (continue, wait, switch, retry, abandon), task success rate, decision latency across model families (Qwen, Llama, Mistral, frontier APIs) and deadline framings. | **Preliminary (Stage A):** $N=20$, `qwen3:8b`. Latency rise ($13\times$) gave 0.0 pp shift; textual notice gave $-64.5$ pp shift ($84\%$ wait). Follow-up multi-model replication pre-registered in Amendment 4 to test whether latency-insensitivity and deferral dominance generalize across model architectures and prompt framings. |
| **RQ3: Coupled Interaction** | Does combining QPC with semantic backpressure outperform the individual layers, and under what conditions? | Factorial controller-by-feedback evaluation: Controller (Static Cap, Adaptive Gradient Limiter, QPC) $\times$ Feedback Policy (No Feedback, Calibrated Semantic Hint) under matched workloads. | **Protocol Formulated (Study C / Amendment 5):** Factorial protocol separating controller comparison from feedback policy evaluation to measure main effects and the interaction term $\Delta_{\text{interaction}}$. |
| **RQ4: Collective Dynamics & Robustness** | What adverse collective effects (synchronization, retry bursts, staleness) emerge from semantic feedback, and how can they be mitigated? | Synchronization index $H$, spectral peak of load share, retry amplification ratio, stale-tool quality drop, utility metric $U$ (answers delivered $\le 2\,\text{s}$). | **Pilot Harness Committed (Study B / Amendment 4):** Evaluates signal policies under QPC: tests whether broadcast feedback ($B_2$) induces herding ($H > 1$), and whether randomized marking ($B_3$) suppresses synchronization ($H \approx 1$) while preserving task utility ($U$). |

---

## 3. Ten-Section Manuscript Architecture

### Section 00: Abstract & Keywords
- **Core Elements:** (1) Problem: Multi-agent contention degrading tool tail latency; (2) Gap: Decoupled infrastructure control vs. oblivious agent planners; (3) Integrated Mechanism: QPC safe concurrency discovery + calibrated semantic backpressure; (4) Experimental Methodology: Physical testbed + multi-model agent trials; (5) Evaluated Questions: We evaluate whether latency-insensitivity replicates across model families, and test whether coordinating QPC capacity discovery with randomized semantic hints prevents collective synchronization and preserves task utility.
- **Keywords:** Model Context Protocol (MCP), Multi-Agent Systems, Adaptive Concurrency Control, Semantic Backpressure, Quality of Service (QoS), Tail Latency.

### Section 01: Introduction
- **1.1 Multi-Agent Tool Serving:** Proliferation of autonomous agents invoking external tools via MCP; bounded resources (connection pools, rate limits) becoming the primary bottleneck.
- **1.2 Limits of Infrastructure-Only Control:** Fixed caps fail under unknown or shifting capacity; reactive adaptive limiters oscillate; oblivious clients retry blindly upon rejection.
- **1.3 Limits of Agent-Only Feedback:** Agents ignore raw latency without explicit text; shared broadcast feedback risks synchronized pulsing and herding.
- **1.4 The Coupled-Control Gap:** Lack of coordination between infrastructure admission sizing and agent behavioral backpressure.
- **1.5 Research Questions & Contributions:** Formal statement of RQ1–RQ4 and summary of experimental validations.

### Section 02: Related Work & Research Gap
- **2.1 Adaptive Concurrency & External Scheduling:** Schroeder et al. (ICDE 2006) foundational external queueing outside database pools; Netflix `concurrency-limits` and Envoy gradient controller.
- **2.2 Overload in Agent Workloads:**
  - *CONCUR (ICML 2026):* Regulates batch LLM inference admission using runtime GPU KV-cache headroom. *Distinction:* CONCUR targets GPU inference memory for batch prompt processing; MCP-QoS governs external, heterogeneous tool backends (connection pools, web APIs) via transport-level JSON-RPC semantic backpressure. We do not claim to be the first to apply congestion control to agentic systems generally.
  - *HiveMind (arXiv:2604.17111):* Provides transparent proxy admission, rate-limit tracking, AIMD backpressure, circuit breaking, token budgeting, and priority queuing. *Distinction:* HiveMind focuses on LLM API rate limits and token budgets; MCP-QoS actively probes unknown/shifting downstream tool pool capacity and evaluates agent behavioral interpretation of calibrated waiting-time hints versus conventional HTTP error codes.
- **2.3 Infrastructure-Aware Agent Orchestration & Tool Selection:**
  - *INFRAMIND (arXiv:2606.11440):* Embeds infrastructure awareness into multi-agent planning via joint RL training. *Distinction:* INFRAMIND requires specialized policy training at the inference layer; MCP-QoS evaluates zero-training, runtime semantic backpressure for unmodified agents.
  - *PeakBench (arXiv:2608.24509):* Benchmarks resource-aware tool invocation. *Distinction:* PeakBench studies isolated tool selection; MCP-QoS evaluates closed-loop collective dynamics, multi-agent synchronization, and tail latency across shared backends.
- **2.4 MCP Serving Infrastructure:** Cloud-scale MCP gateways, routing, session management, and tool registry recommendation.
- **2.5 Synthesis & Gap Matrix:**
  | Dimension | Schroeder et al. | Netflix / Envoy | HiveMind | CONCUR | INFRAMIND | PeakBench | **MCP-QoS (Ours)** |
  |---|---|---|---|---|---|---|---|
  | **Target Layer** | Database Server | Service Mesh | Agent HTTP Proxy | LLM Inference | Inference / Workflow | Tool Execution | **MCP Tool Serving** |
  | **Resource Model** | DB Threads | In-flight RPCs | Rate-limited API | GPU KV-Cache | GPU Clusters | Synthetic Tokens | **Heterogeneous Backends** |
  | **Capacity Source** | MVA Model | Latency Gradient | Fixed/Reactive | Cache Headroom | Static Cluster Map | Benchmark Limits | **Online Capacity Probing** |
  | **Agent Client Model** | Oblivious | Oblivious | Oblivious | Batch Queue | Trained RL Policy | Isolated Planner | **Unmodified LLM Agents** |
  | **Congestion Channel**| Delay / Rejection| 429 / 503 HTTP | AIMD / Delay | Admission Gate | Hidden Embeddings | Benchmark Prompt | **Calibrated Semantic Hints**|
  | **Collective Study** | Queueing Theory | Systems Sim | None | Batch Throughput | Scheduler Bench | Single Agent | **Synchronization Index ($H$)**|

### Section 03: System Model & Problem Formulation
- **3.1 Workload & Resource Model:** Agents $N$, service time $S$, think time $Z$, tool backends $b \in \mathcal{B}$ with unknown capacity $c_b$.
- **3.2 Infrastructure Admission Loop:** Gate queue $Q_b$, Start-Time Fair Queueing (SFQ) virtual finishing tags, probe-identified operating limit $\hat{c}_b^{\text{adm}}$.
- **3.3 Agent Behavioral Response Model:** Action space $\mathcal{A} = \{\text{proceed}, \text{wait}, \text{switch}, \text{retry}, \text{abandon}\}$. Response probabilities: deferral $p_w = f_d(\hat{w})$, switching $p_s = f_v(\hat{w})$.
- **3.4 Coupled Demand-Capacity Dynamics:** Closed-network knee $N^* = c(1 + Z_{\text{eff}}/S)$ as baseline benchmark for oblivious clients; effective think time $Z_{\text{eff}} = Z + p_w \hat{w}$.
- **3.5 Delay Stability (Stylized Local Model):** Linearized delay-differential heuristic:
  $$\dot{y}(t) = -\kappa y(t) - \kappa \varphi y(t - \Delta)$$
  Characteristic equation: $\lambda + \kappa + \kappa \varphi e^{-\lambda \Delta} = 0$. Local stability criterion: $\kappa \Delta \varphi < \frac{\pi}{2}$.
  *Scoping:* This local continuous approximation illustrates how non-zero feedback delay $\Delta$ and high sensitivity $\varphi > 1$ can induce oscillatory instability, motivating probabilistic early marking. It is not presented as a global nonlinear proof for discrete LLMs; empirical stability is tested via the synchronization index $H$.
- **3.6 Objectives & Constraints:** Interactive SLO compliance ($P(L \le 150\,\text{ms}) \ge 0.99$), task utility $U$, synchronization bound $H \approx 1$.

### Section 04: MCP-QoS Architecture & Integrated Mechanism
- **4.1 End-to-End Pipeline:** Transparent JSON-RPC interceptor, classifier table, per-backend gate, upstream multiplexer.
- **4.2 Online Concurrency Identification (QPC):** Descent schedule, dwell window, plateau detection threshold $\theta = 0.65$, persistent warm start.
- **4.3 Congestion-State Representation:** Calibrated wait estimator $\hat{w}_b = \frac{Q_b \hat{S}_b}{\hat{c}_b}$.
- **4.4 Calibrated Semantic Backpressure Policy:**
  - Independent Bernoulli trial per eligible request: $M_i \sim \operatorname{Bernoulli}(q_t)$, where
    $$q_t = \operatorname{clip}\left(\frac{\hat{w}_b - w_0}{w_1 - w_0}, 0, 1\right)$$
    with $w_0 = 150\,\text{ms}$ and $w_1 = 1,000\,\text{ms}$.
  - *High-Congestion Saturation:* At $\hat{w}_b \ge w_1$, $q_t = 1.0$. Secondary sensitivity analyses evaluate an upper probability ceiling ($q_{\max} = 0.85$) and random delay jitter $\tau \sim U(0, \Delta_{\text{jitter}})$ to assess saturation behavior.
  - *Hint Semantics:* An omitted hint signifies the absence of backpressure, not an affirmative guarantee of healthy backend capacity.
- **4.5 Coupled Safeguards:** Random early marking to break phase synchronization; retry budgets; alternative tool staleness tracking.
- **4.6 Algorithms & Pseudocode:** Complete algorithms for QPC probe loop and hint rendering.
- **4.7 Operational Overhead:** $\sim 0.08\,\text{ms}$ parsing overhead; zero token overhead during uncongested operation.

### Section 05: Experimental Methodology
- **5.1 Test Environment:** Dual-socket server, PostgreSQL 16 on dedicated port, FastAPI proxy, Ollama inference runner.
- **5.2 Workloads & Regimes:** Interactive lookup queries ($10$-call units), background batch analytical callers; stationary and step-down capacity regimes ($10 \to 6$ pool resize).
- **5.3 Models & Prompts:** `qwen3:8b`, `llama3.1:8b`, `mistral:7b`, `gpt-4o-mini`; prompt variants P1 (qualitative), P2 (hard deadline), P3 (latency penalty).
- **5.4 Baselines:** Tuned static cap ($c=8$), Netflix `concurrency-limits` gradient limiter, standalone QPC, QPC + semantic backpressure.
- **5.5 Study A Protocol (Isolated Agent Response):** Cells A1–A4 across models and prompt framings.
- **5.6 Study B Protocol (Three-Arm Signal Policy Pilot):**
  - Arms B1 (No signal), B2 (Broadcast hint), B3 (Randomized marking).
  - 9 runs (3 $\times$ B1, 3 $\times$ B2, 3 $\times$ B3), 60 rounds, 20 agents ($N=10,800$ decisions).
  - *Experimental Unit & Statistical Scoping:* The run ($N_{\text{runs}} = 3$ per condition) is the independent unit of replication. The 10,800 decisions are temporally clustered observations within runs. This 9-run campaign is explicitly an exploratory pilot to estimate run-to-run variance and conduct power/precision sizing for confirmatory runs.
- **5.7 Study C Protocol (Factorial Controller-by-Feedback Experiment):**
  - Full $3 \times 2$ (or $2 \times 2$) factorial design crossing:
    - Infrastructure Controller: [Tuned Static Cap, Adaptive Gradient Limiter, QPC]
    - Feedback Policy: [No Semantic Feedback, Calibrated Semantic Hint]
  - Estimates main effects of controller and feedback, and the interaction effect $\Delta_{\text{interaction}}$ on interactive p99 latency, SLO compliance, and useful throughput.
- **5.8 Statistical Estimators:** Paired agent bootstrap for $\Delta_{\text{signal}}$; moving-block bootstrap (block 5, 10,000 resamples) for $H$ and $U$.

### Section 06: Results
- **6.1 RQ1: Infrastructure Control:** Validation of QPC capacity identification (RQ7), tail latency control under stationary and shifting capacity (RQ6), comparison to Netflix gradient limiter (RQ4).
- **6.2 RQ2: Agent Behavioral Response:** Preliminary findings from `qwen3:8b` pilot; multi-model replication evaluating whether latency-insensitivity and deferral dominance generalize across model architectures and prompt framings.
- **6.3 RQ3: Coupled Controller-by-Feedback Interaction:** Factorial evaluation (Study C) testing whether coordinating QPC with semantic backpressure reduces tail latency and improves task completion beyond the individual components alone.
- **6.4 RQ4: Collective Dynamics & Trade-offs:** Evaluation of whether broadcast feedback induces herding ($H_{B2} > 1$) and whether randomized marking restores desynchronization ($H_{B3} \approx 1$) while preserving task utility ($U$).
- **6.5 Sensitivity & Robustness:** Knee threshold sweep ($\theta \in [0.5, 0.9]$), prompt sensitivity, alternative tool staleness penalties, and high-congestion saturation behavior ($q_{\max} = 0.85$).

### Section 07: Discussion
- **7.1 Mechanism of Interaction:** Why capacity-aware admission and randomized semantic hints reinforce each other.
- **7.2 Implications for MCP Metadata and Gateway Design:** Practical considerations for gateway header extensions and protocol metadata.
- **7.3 Limitations of Extrapolation:** Guardrails on generalizing to human-in-the-loop workflows or heterogeneous multi-tenant clusters.
- **7.4 Design Guidelines:** Practical rules for setting $w_0, w_1$ and probe dwell times in production deployments.

### Section 08: Limitations & Threats to Validity
- Model-specific prompt compliance; reliance on synthetic query content; single-node admission state; prompt injection vulnerability via unauthenticated tool results; clustered observation variance in pilot runs.

### Section 09: Reproducibility & Availability
- Public repository structure, Dockerized reproduction stacks, frozen prompt fingerprints (`rendered_sha256`), random seed logs.

### Section 10: Conclusion
- Summary of verified claims; coupled control as the necessary paradigm for tool-serving infrastructures.

---

## 4. Anchor Figures & Tables Specification

1. **Figure 1 (Architecture):** Dual-feedback loop block diagram contrasting the fast internal admission loop with the outer agent behavioral loop.
2. **Figure 2 (Capacity & Latency):** Throughput plateau $X(c^{\text{adm}})$ and tail latency cliff comparing Static Cap, Netflix Adaptive Limiter, and QPC Safe Operating Concurrency across operating regimes.
3. **Figure 3 (Agent Decisions):** Grouped bar charts showing action shares (Wait, Switch, Proceed) across models and signal formats (Study A).
4. **Figure 4 (Controller-by-Feedback Interaction):** Factorial interaction plot showing interactive tail latency and SLO compliance across [Static / Adaptive / QPC] × [No Signal / Calibrated Backpressure] (Study C).
5. **Figure 5 (Collective Dynamics):** Multi-agent timeline tracking queue occupancy, active agents, and retry bursts under Broadcast (B2) vs. Randomized Marking (B3) (Study B).
6. **Figure 6 (Performance–Utility Trade-Off):** Pareto frontier of Interactive Tail Latency vs. Task Utility $U$, illustrating utility collapse under uncoordinated waiting.

---

## 5. Terminology & Theoretical Guards

* **Safe Operating Concurrency vs. Physical Capacity:** QPC probes down to identify a *safe operating concurrency limit* $\hat{c}^{\text{adm}}$ where throughput saturates and queueing remains externalized. The paper must never claim discovery of internal physical hardware limits (e.g., CPU core counts or buffer sizes) unless directly validated.
* **Dual-Loop Nonlinear Coupling:** Agent responses are stochastic and non-stationary. The closed-network formula $N^* = c(1+Z/S)$ is strictly a baseline benchmark for oblivious systems.
* **Proposition 1 Scoping:** The delay-stability condition is a stylized local linear approximation that illustrates feedback delay risks and motivates the continuous marking ramp; empirical stability is evaluated via the synchronization index $H$.
* **Statistical Unit of Inference:** Individual agent decisions within runs are clustered observations. Independent replication is defined at the run level ($N_{\text{runs}}$).
