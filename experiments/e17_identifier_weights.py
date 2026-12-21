"""E17 -- separate the capacity identifier from the tier weights (docs/22).

E7 compared QPC (weights 8/5/1) with the gradient limiter (weights 1/1/1), so the two factors
moved together. This crosses them, and adds a static cap equal to the true pool as a reference.
Workload, windows and scoring are E7's, imported unchanged; the controllers are the published
ones, run with only their weight constant replaced.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

import httpx

TIERED = {"interactive": 8.0, "batch": 5.0, "background": 1.0}
EQUAL = {"interactive": 1.0, "batch": 1.0, "background": 1.0}
WEIGHTS = {"tiered": TIERED, "equal": EQUAL}
# policy -> (identifier, weights)
POLICIES = {"qpc_tiered": ("qpc", "tiered"), "qpc_equal": ("qpc", "equal"),
            "grad_tiered": ("grad", "tiered"), "grad_equal": ("grad", "equal"),
            "oracle_tiered": ("oracle", "tiered"),
            "guard_tiered": ("guard", "tiered")}      # E21 (docs/25); not part of E17


def controller(kind: str, weights: str, proxy: str, log: str) -> None:
    w = WEIGHTS[weights]
    if kind == "qpc":
        from control import optimizer, qpc_controller
        optimizer.WEIGHT_PRESETS[0].update(w)
        qpc_controller.run(proxy, 1.0, 0.05, 4, 32, 0.0, log, 2.0, warm_start=False)
    elif kind == "guard":
        from control import guarded_probe
        guarded_probe.run(proxy, log, w)
    else:
        from experiments import adaptive_limiter
        adaptive_limiter.EQUAL.update(w)
        adaptive_limiter.run(proxy, 1.0, "postgres", 32, 0.4, log)


def run(a: argparse.Namespace) -> None:
    from experiments.e7_qpc_vs_static import _score, run_timed_load
    kind, wname = POLICIES[a.policy]
    base = a.target.rsplit("/", 1)[0]
    os.makedirs(a.out, exist_ok=True)
    stem = os.path.join(a.out, f"e17_{a.regime}_{a.policy}")
    cap = a.pool if kind == "oracle" else 8
    with httpx.Client(timeout=10.0) as c:
        c.post(f"{base}/control/config", json={
            "qos_enabled": True, "weights": WEIGHTS[wname],
            "caps": {"postgres": cap, "external_api": 8}}).raise_for_status()
    ctl = None
    if kind != "oracle":
        ctl = subprocess.Popen([sys.executable, "-m", "experiments.e17_identifier_weights",
                                "--controller", kind, "--weights", wname, "--proxy", base,
                                "--log", stem + ".controller.jsonl"])
    plan = ([("interactive", i) for i in range(8)] + [("batch", i) for i in range(28)]
            + [("background", i) for i in range(28)])
    try:
        rows = run_timed_load(plan, a.warmup + a.duration, a.target)
        with httpx.Client(timeout=10.0) as c:
            final = c.get(f"{base}/control/state").json().get("config")
        if ctl is not None and ctl.poll() is not None:
            raise SystemExit(f"controller exited early ({ctl.returncode})")
    finally:
        if ctl is not None:
            ctl.terminate()
            ctl.wait(timeout=10)
    with open(stem + ".csv", "w") as fh:
        fh.write("agent_id,tier,tool,t_rel_s,latency_ms,ok\n")
        fh.writelines(",".join(map(str, r)) + "\n" for r in rows)
    steady, js = _score([r for r in rows if r[3] >= a.warmup])
    full, jf = _score(rows)
    with open(stem + ".meta.json", "w") as fh:
        json.dump({"experiment": "e17", "regime": a.regime, "pool": a.pool, "policy": a.policy,
                   "identifier": kind, "weights": wname, "warmup_s": a.warmup,
                   "duration_s": a.duration, "steady": steady, "J_steady": js,
                   "full": full, "J_full": jf, "final_config": final}, fh, indent=2)
    print(a.regime, a.policy, steady["interactive"], flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--controller", choices=["qpc", "grad", "guard"])
    p.add_argument("--weights", choices=list(WEIGHTS))
    p.add_argument("--proxy")
    p.add_argument("--log")
    p.add_argument("--policy", choices=list(POLICIES))
    p.add_argument("--regime")
    p.add_argument("--pool", type=int)
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--warmup", type=float, default=18.0)
    p.add_argument("--duration", type=float, default=25.0)
    p.add_argument("--out")
    a = p.parse_args()
    if a.controller:
        controller(a.controller, a.weights, a.proxy, a.log)
    else:
        run(a)


if __name__ == "__main__":
    main()
