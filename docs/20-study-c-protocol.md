# 20 — Study C Pre-Registration Protocol Specification

**Status:** PRE-REGISTERED (FROZEN PRIOR TO DATA COLLECTION)  
**Date:** 2026-10-12  
**Target Venue:** IEEE Transactions on Network and Service Management (TNSM)  
**Parent Protocols:** `docs/17-phase3-pilot-design.md`, `docs/18-unified-manuscript-spec.md`, `docs/19-execution-audit.md`  

---

## 1. Core Research Question & Hypothesis

### Central Scientific Question
Does coordinating infrastructure-side admission control (QPC) with agent-side semantic feedback provide a super-additive joint benefit over their separate application in shared MCP tool environments?

### Primary Hypothesis
$$\mathcal{H}_1: \quad \Delta_{\mathrm{interaction}} > 0$$

Calibrated semantic backpressure ($F_1$) reduces queueing contention and preserves tail latency more effectively when paired with dynamic capacity discovery (QPC) than when paired with a static concurrency cap or a reactive gradient limiter.

> [!IMPORTANT]
> **Integrity Constraint:** This interaction is pre-registered strictly as an **empirical hypothesis**, not an established finding. If the interaction contrast is zero or negative ($\Delta_{\mathrm{interaction}} \le 0$), the null result will be reported honestly.

---

## 2. Factorial Experimental Design ($3 \times 2$)

The experiment crosses three concurrency controllers with two feedback modes:

| Cell | Concurrency Controller (Factor 1) | Congestion Feedback (Factor 2) | Operating Description |
|:---:|---|---|---|
| **C1** | Static Cap ($c=4$) | $F_0$: No Signal | Fixed admission cap; opaque queueing/errors. |
| **C2** | Static Cap ($c=4$) | $F_1$: Calibrated Backpressure | Fixed admission cap + natural-language wait estimate. |
| **C3** | Adaptive Limiter (Netflix/Gradient2) | $F_0$: No Signal | Reactive AIMD latency-gradient limiter; no feedback. |
| **C4** | Adaptive Limiter (Netflix/Gradient2) | $F_1$: Calibrated Backpressure | Reactive limiter + natural-language wait estimate. |
| **C5** | QPC (Capacity Identification) | $F_0$: No Signal | Online knee identification & WFQ admission; no feedback. |
| **C6** | QPC (Capacity Identification) | $F_1$: Calibrated Backpressure | Full integrated MCP-QoS system (autonomous control + backpressure). |

---

## 3. Feedback Mechanism Specification ($F_1$)

In feedback cells ($F_1$), the proxy calculates the estimated backend queue wait:
$$\hat{w}_b = \frac{Q_b \hat{S}_b}{\hat{c}_b}$$
where $Q_b$ is the current queue depth, $\hat{S}_b$ is the service time floor, and $\hat{c}_b$ is the controller-identified effective capacity.

The marking probability ramp is:
$$q_t = \operatorname{clip}\left(\frac{\hat{w}_b - w_0}{w_1 - w_0}, 0, 1\right)$$
with calibrated parameters $w_0 = 150\,\text{ms}$ (interactive SLO target) and $w_1 = 1,000\,\text{ms}$ (saturation ceiling). Each request undergoes an independent Bernoulli trial $M_i \sim \operatorname{Bernoulli}(q_t)$ to inject the calibrated semantic notice and expected wait into tool returns.

---

## 4. Single Primary Outcome & Secondary Metrics

### Single Primary Outcome
**Interactive Tier SLO Compliance ($\beta_{\mathrm{interactive}} \in [0, 1]$):**
$$\beta_{\mathrm{interactive}} = \frac{1}{N_{\mathrm{int}}} \sum_{j=1}^{N_{\mathrm{int}}} \mathbf{1}\left(\text{success}_j \land \text{latency}_j \le 150\,\text{ms}\right)$$
Evaluated post-warmup ($t \ge 18.0\,\text{s}$). A failed call counts as non-compliant.

### Secondary Confirmatory Outcomes
1. **Task Utility ($U \in [0, 1]$):**
   $$U = \frac{1}{N_{\mathrm{agent-rounds}}} \sum_{k} \mathbf{1}\left(\text{correct}_k \land \text{delivered}_k \le 2.0\,\text{s}\right)$$
   Evaluated with non-inferiority criterion: lower bound of 95% CI for $U_{F_1} / U_{F_0} \ge 0.95$.
2. **Interactive $p^{99}$ Latency (ms):**
   Tail latency across successful interactive calls.

---

## 5. Primary Estimand & Interaction Contrast

The primary interaction contrast is:
$$\Delta_{\mathrm{interaction}} = \left(\bar{\beta}_{\mathrm{QPC}, F_1} - \bar{\beta}_{\mathrm{QPC}, F_0}\right) - \left(\bar{\beta}_{\mathrm{Static}, F_1} - \bar{\beta}_{\mathrm{Static}, F_0}\right)$$

- **Direction of Beneficial Effect:** $\Delta_{\mathrm{interaction}} > 0$.
- **Interpretation:** Calibrated semantic backpressure provides a greater increment in SLO attainment under QPC (where wait hints reflect true capacity) than under a static cap (where wait estimates can be systematically miscalibrated).

---

## 6. Statistical Unit, Model & Inferential Test

### Experimental Unit
The independent randomized experimental unit is the **independent execution run** ($R$). The request-level tool calls and agent rounds within a run are autocorrelated observations and will not be pooled as independent samples.

### Statistical Model
Two-way fixed-effects linear model on run-level means:
$$Y_{ijk} = \mu + \alpha_i + \gamma_j + (\alpha\gamma)_{ij} + \epsilon_{ijk}$$
where $i \in \{\text{Static}, \text{Adaptive}, \text{QPC}\}$, $j \in \{F_0, F_1\}$, $k \in \{1, \dots, N_{\mathrm{reps}}\}$, and $\epsilon_{ijk} \sim \mathcal{N}(0, \sigma^2)$.

- **Primary Test:** Two-sided $t$-test on the interaction contrast $(\alpha\gamma)_{3,2} - (\alpha\gamma)_{1,2}$ with $\alpha = 0.05$ and $6(N_{\mathrm{reps}} - 1)$ degrees of freedom.
- **Robustness Check:** Non-parametric permutation test shuffling condition labels across runs (10,000 permutations).

---

## 7. Power Sizing & Sample-Size Determination

### Accounting for Pilot Uncertainty
Study B's 3 repetitions per arm provide an initial pilot variance estimate $\hat{\sigma}^2_{\mathrm{pilot}}$, but carries only $\nu = 2$ degrees of freedom. To avoid under-powering Study C from a noisy pilot variance:
1. We compute the **conservative upper 80% confidence bound on the error variance**:
   $$\sigma^2_{\mathrm{conservative}} = \frac{\nu \hat{\sigma}^2_{\mathrm{pilot}}}{\chi^2_{0.20, \nu}}$$
2. Using $\sigma_{\mathrm{conservative}}$, the required repetitions per cell are computed targeting $\alpha = 0.05$ and power $1 - \beta = 0.80$ to detect an interaction of $\delta \ge 5.0$ percentage points ($0.05$ in compliance):
   $$N_{\mathrm{reps}} \ge 2 \left(\frac{z_{0.025} + z_{0.20}}{\delta / \sigma_{\mathrm{conservative}}}\right)^2$$
3. **Minimum Sample Floor:** Regardless of the pilot estimate, $N_{\mathrm{reps}} \ge 5$ independent runs per cell (total $\ge 30$ runs) will be required.

---

## 8. Data Windows & Exclusion Rules

1. **Dual Window Reporting:**
   - **Steady-State Window ($t \ge 18.0\,\text{s}$):** Primary evaluation window for steady-state control quality.
   - **Full-Run Window ($0 \le t \le 44.0\,\text{s}$):** Secondary evaluation window capturing initial capacity-probing convergence cost.
2. **Exclusion Criteria:**
   - A run is declared invalid and discarded only if upstream proxy crash or infrastructure failure causes $> 5\%$ dropped calls due to infrastructure fault (HTTP 502/503 from bridge crash).
   - No individual requests will be discarded within valid runs.
3. **Stopping Rule:**
   - All pre-registered runs must be completed before computing summary statistics. No interim stopping for early success or failure.
