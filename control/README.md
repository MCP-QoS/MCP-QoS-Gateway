# control/ — Control plane (Phases 3–4, stretch P6)

The "brain" of the thesis (plan section 6 + 7). Implemented after the data plane and
the queueing model existed. Modules:

- `qnetwork_model.py` — **(C-B, Phase 3, Gate G3 PASS)** closed queueing-network model
  (load-dependent MVA) of the agent stack; predicts R(N), throughput, utilization and
  the contention-migration knee N* = c·(1+Z/S). Validated vs the real backend
  (MAPE 7.4% in the saturating regime).
- `estimator.py` — **(C-D, Phase 4)** online estimation from the proxy's telemetry
  window: per-tier arrival rate + tail ratio, per-backend service-time floor S_b
  (asymmetric EWMA), *effective* capacity ĉ_b via the utilization law (ĉ = λ·S at
  saturation), offered population N_b via Little's law, and a z-score change-point
  flag that lets the controller override its dwell timer on regime change.
  (`ruptures`-based change-point detection is the P6 upgrade.)
- `optimizer.py` — **(C-A, Phase 4)** budgeted placement optimization: argmax over
  x = (e_MCP, {c_b}, {w_π}) of J(x) = Σ_π v_π·β̂_π(x). Implemented as the plan's
  guided heuristic (exhaustive over a small discrete lattice, per-backend separable,
  <1 ms per solve); the OR-Tools MILP becomes worthwhile once the K-replica scale-out
  dimension is actuated on k8s.
- `qpc_controller.py` — **(C-A, Phase 4)** the QoS Placement Controller: receding-
  horizon loop (observe → estimate → optimize → actuate) with hysteresis (ε on the
  predicted objective), min dwell (regime change overrides), and a safe static
  fallback when telemetry disappears. Actuates the proxy via POST /control/config.
- `learner_bandit.py` — *stretch (P6)* contextual-bandit / RL policy compared against
  MPC. Not yet implemented.

Evaluated by `experiments/e7_qpc_vs_static.py` (`make e7`, Gate G4): QPC vs
{baseline FIFO, static Phase-2 config, alternate static} across regimes that differ in
the backend's real concurrency.
