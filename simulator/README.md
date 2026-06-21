# simulator/ — Calibrated discrete-event twin (Phase 5, stretch P7)

SimPy model of the exact topology (load gen → optional API scheduler → MCP proxy/scheduler
→ K stateless instances → shared backend). Plan section 6.13 (C-E).

- `des_model.py` — the discrete-event model.
- `calibrate.py` — fit sim params to testbed E1/E4 runs; validate predicted p99 / session-SLO
  within the target error on held-out configs (Gate G5).
- `sweeps.py` — large-scale sweeps the physical rig can't reach: 1000s of agents,
  multi-backend federation, cross-tenant isolation.

Status: placeholder. Build after the testbed produces calibration data (post Phase 1/4).
