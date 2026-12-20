"""E19: replay the recorded sessions through the gateway under each QoS policy (docs/23).

Replay rule and statistics are E18's (replay.py); controllers are the published ones via E17's
launcher. A fresh gateway is started per run. Light agents are interactive, heavy agents batch.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import httpx

from experiments.agent_trace.replay import agent, compile_session, stats
from experiments.agent_trace.summarize import load
from experiments.e17_identifier_weights import WEIGHTS

PORT = 8022
BASE = f"http://127.0.0.1:{PORT}"
# policy -> (kind, weights, initial cap)
POLICIES = {"none": (None, "equal", 8), "cap8_equal": ("fixed", "equal", 8),
            "cap8_tiered": ("fixed", "tiered", 8), "cap4_tiered": ("fixed", "tiered", 4),
            "grad_tiered": ("grad", "tiered", 32), "qpc_tiered": ("qpc", "tiered", 32)}
E21 = {**POLICIES, **{f"cap{c}_tiered": ("fixed", "tiered", c) for c in (1, 2, 4, 8, 16, 32)},
       "guard_tiered": ("guard", "tiered", 32),      # docs/25
       "netflix_tiered": ("window", "tiered", 32),   # docs/24
       "netflix_call_tiered": ("call", "tiered", 32)}
MAIN, SIDE = list(POLICIES), ["none", "cap8_tiered", "grad_tiered", "qpc_tiered"]
TIER = {"light": "interactive", "heavy": "batch"}


def stop_proc(p: subprocess.Popen | None) -> None:
    if p is not None and p.poll() is None:
        p.terminate()
        p.wait(timeout=10)


async def load_run(pools: dict, n: int, key: str, stop: float) -> list[dict]:
    rows: list[dict] = []
    limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
    clients = {k: httpx.AsyncClient(limits=limits, headers={"x-agent-tier": t}) for k, t in TIER.items()}
    try:
        t0 = time.perf_counter()
        kinds = ["heavy" if i % 2 else "light" for i in range(n)]
        # return_exceptions: a failed HTTP call must not silently end the run; it raises below
        res = await asyncio.gather(*(agent(clients[k], f"{BASE}/mcp", k, pools[k], random.Random(f"{key}:{i}"),
                                           t0, stop, rows) for i, k in enumerate(kinds)), return_exceptions=True)
        bad = [r for r in res if isinstance(r, BaseException)]
        if bad:
            raise RuntimeError(f"{len(bad)} agents died: {bad[0]!r}")
    finally:
        for c in clients.values():
            await c.aclose()
    return rows


def run(a: argparse.Namespace, pools: dict, rep: int, n: int, policy: str, stop: float) -> None:
    kind, wname, cap = E21[policy]
    stem = Path(a.out) / f"{policy}_n{n}_r{rep}"
    log = open(f"{stem}.gateway.log", "w")
    env = {**os.environ, "QOS_ENABLED": "0", "MCP_SERVER_URL": a.bridge, "MCP_TRACE_PATH": f"{stem}.trace.jsonl"}
    gw = subprocess.Popen([sys.executable, "-m", "uvicorn", "dataplane.proxy:app", "--host", "127.0.0.1",
                           "--port", str(PORT), "--log-level", "warning"], env=env, stdout=log, stderr=log)
    ctl = None
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{BASE}/healthz", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(.1)
        else:
            raise RuntimeError("gateway not ready")
        httpx.post(f"{BASE}/control/config", json={"qos_enabled": kind is not None, "weights": WEIGHTS[wname],
                                                   "caps": {"postgres": cap}}).raise_for_status()
        if kind in ("grad", "qpc", "guard"):
            ctl = subprocess.Popen([sys.executable, "-m", "experiments.e17_identifier_weights", "--controller", kind,
                                    "--weights", wname, "--proxy", BASE, "--log", f"{stem}.controller.jsonl"])
        elif kind in ("window", "call"):
            ctl = subprocess.Popen([sys.executable, "-m", "experiments.netflix_limiter", "--mode", kind, "--proxy", BASE,
                                    "--trace", f"{stem}.trace.jsonl", "--log", f"{stem}.controller.jsonl"])
        start = time.time()
        rows = asyncio.run(load_run(pools, n, f"{a.seed}:{rep}:{n}", stop))
        if ctl is not None and ctl.poll() is not None:
            raise RuntimeError("controller exited early")
        final = httpx.get(f"{BASE}/control/state").json()["config"]
    finally:
        stop_proc(ctl)
        stop_proc(gw)
        log.close()
    Path(f"{stem}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    s = stats(rows, a.warmup, stop)
    Path(f"{stem}.meta.json").write_text(json.dumps(
        {"experiment": a.experiment, "policy": policy, "agents": n, "rep": rep, "t_start": start, "warmup_s": a.warmup,
         "stop_s": stop, "errors": sum(r["error"] for r in rows),
         "lost": sum("lost" in r for r in rows), "steady": s, "final_config": final}, indent=1))
    print(policy, n, rep, json.dumps(s), flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("out", "light", "heavy", "fs-root", "bridge"):
        p.add_argument(f"--{k}", required=True)
    p.add_argument("--warmup", type=float, default=18)
    p.add_argument("--duration", type=float, default=42)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--smoke", action="store_true", help="one short run per policy")
    p.add_argument("--resume", action="store_true", help="finish an interrupted plan; completed runs are kept")
    p.add_argument("--experiment", choices=["e19", "e20", "e21"], default="e19")
    p.add_argument("--cells", help="e20, e21: agents:repetitions:policy,policy;...")
    a = p.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=a.resume)
    pools = {k: [c for c in (compile_session(s, a.fs_root) for s in load(Path(d))) if c[0]]
             for k, d in (("light", a.light), ("heavy", a.heavy))}
    plan = [(r, 160, q) for r in range(5) for q in MAIN] + [(r, n, q) for r in range(3) for n in (80, 320) for q in SIDE]
    if a.cells:
        plan = [(r, int(n), q) for n, reps, qs in (c.split(":") for c in a.cells.split(";"))
                for r in range(int(reps)) for q in qs.split(",")]
    if a.smoke:
        plan = [(0, 40, q) for q in MAIN]
    random.Random(a.seed).shuffle(plan)
    if a.resume:
        assert json.loads((Path(a.out) / "plan.json").read_text())["plan"] == [list(x) for x in plan]
        plan = [x for x in plan if not (Path(a.out) / f"{x[2]}_n{x[1]}_r{x[0]}.meta.json").exists()]
        print(f"resuming: {len(plan)} runs left", flush=True)
    else:
        (Path(a.out) / "plan.json").write_text(json.dumps({**vars(a), "plan": plan}, indent=1))
    for rep, n, policy in plan:
        run(a, pools, rep, n, policy, a.warmup + a.duration)
    print("E19-COMPLETE", flush=True)


if __name__ == "__main__":
    main()
