# control/ — Control plane (Phases 3–4, stretch P6)

The "brain" of the thesis (plan section 6 + 7). Implemented after the data plane and
the queueing model exist. Planned modules:

- `estimator.py` — online estimation of per-tool service-time distributions, effect/cost
  classes, per-tier arrival processes, backend service rate μ_b (EWMA + change-point
  detection via `ruptures`). Feeds the model. **(C-D)**
- `qnetwork_model.py` — open queueing-network model of the agent stack; computes predicted
  session-SLO and the bottleneck node as a function of placement. Fast fixed-point solver
  callable per control interval. **(C-B)**
- `optimizer.py` — budgeted placement optimization (OR-Tools MILP / guided heuristic):
  choose `{enforce@MCP, enforce@API, K, w_π, c_b}` to maximize weighted session-SLO. **(C-A)**
- `qpc_controller.py` — Model-Predictive Controller: receding-horizon loop, hysteresis +
  min-dwell on the slow scale-out actuator, safe static fallback. **(C-A)**
- `learner_bandit.py` — *stretch* contextual-bandit / RL policy compared against MPC. **(C-D)**

Status: placeholder. Do not start before Gate G3 (queueing model validated).
