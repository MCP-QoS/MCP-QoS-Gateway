"""
E15 — blind capacity identification on a RATE-LIMITED API backend (generality of C-A).

RQ7/E12 showed the controller identifies a PostgreSQL *connection pool*'s size online by
probing. E15 asks whether the same mechanism identifies a structurally different backend: a
rate-limited HTTP API, whose capacity is a *concurrency ceiling*, not a pool. All traffic runs
on `slow_api` -> the `backends/api_stub` bounded-concurrency server, whose limit C is set at
runtime and NEVER disclosed to the controller.

Two independent measurements (mirroring E12), on the `external_api` backend:

  * blind probe (control/qpc_controller): starts wide-open (budget cap 32), descends the
    external_api admission cap while saturated, and settles at the smallest lossless cap ->
    results/e15/qpc_log_e15.jsonl. That settled cap is the BLIND identification.
  * sweep (--sweep): drive a saturating slow_api load and, for a fine grid of external_api
    admission caps, measure backend throughput X(cap) from /control/state; the KNEE of X(cap)
    is the true effective concurrency, independent of what the controller found.

    # stack up (scripts/run_e15.sh brings up api_stub + reference server + proxy):
    python -m experiments.e15_api_blind --blind  --target http://127.0.0.1:8010/mcp
    python -m experiments.e15_api_blind --sweep  --target http://127.0.0.1:8010/mcp
    python -m experiments.e15_api_blind --report
"""
from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing as mp
import os
import statistics
import subprocess
import sys
import time

import httpx

from load_generator.runner import _percentile
from experiments.e12_blind_id import _knee, identified_from_log

# api_stub's runtime concurrency (set by run_e15.sh, never told to the controller).
GROUND_TRUTH_C = int(os.environ.get("E15_GROUND_TRUTH", "6"))
BUDGET_CAP = 32
INT_SLO_MS = 300.0        # slow_api ~ 80-100 ms; 300 ms = "not swamped by contention"
INT_TARGET = 0.99
WEIGHTS = {"interactive": 8, "batch": 5, "background": 1}
CSV = "results/e15/e15_knee.csv"
META = "results/e15/e15_api_blind.meta.json"
QPC_LOG = "results/e15/qpc_log_e15.jsonl"


# ---- blind probe pass: closed-loop slow_api load while the QPC probes external_api ----
def _worker(agent_id, tier, think_ms, duration_s, target, q, barrier):
    import asyncio as _a
    rows = []
    try:
        async def run():
            headers = {"content-type": "application/json", "X-Agent-Tier": tier}
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                         limits=httpx.Limits(max_connections=4)) as c:
                try:
                    barrier.wait(timeout=60)
                except Exception:  # noqa: BLE001
                    pass
                t0 = time.perf_counter(); k = 0
                while (t_rel := time.perf_counter() - t0) < duration_s:
                    body = {"jsonrpc": "2.0", "id": f"{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": "slow_api", "arguments": {"q": f"a{agent_id}"}}}
                    k += 1; tc = time.perf_counter(); ok = False
                    try:
                        r = await c.post(target, json=body, headers=headers)
                        ok = r.status_code == 200 and "error" not in r.json()
                    except Exception:  # noqa: BLE001
                        ok = False
                    rows.append((tier, round(t_rel, 2), round((time.perf_counter()-tc)*1000, 3), ok))
                    if think_ms:
                        await _a.sleep(think_ms / 1000.0)
        _a.run(run())
    finally:
        q.put(rows)


def _run_load(plan, duration_s, target):
    ctx = mp.get_context("spawn"); q = ctx.Queue(); barrier = ctx.Barrier(len(plan))
    procs = [ctx.Process(target=_worker, args=(aid, tier, think, duration_s, target, q, barrier),
                         daemon=True) for tier, aid, think in plan]
    for p in procs:
        p.start()
    rows = []
    for _ in plan:
        rows.extend(q.get())
    for p in procs:
        p.join(timeout=10)
    return rows


def run_blind(args) -> None:
    base = args.target.rsplit("/", 1)[0]
    with httpx.Client(timeout=httpx.Timeout(10.0)) as c:
        # start WIDE OPEN (budget cap) — the controller is told nothing about C.
        c.post(f"{base}/control/config", json={"qos_enabled": True, "weights": WEIGHTS,
                                               "caps": {"external_api": BUDGET_CAP}})
    controller = subprocess.Popen(
        [sys.executable, "-m", "control.qpc_controller", "--proxy", base, "--interval", "1.0",
         "--dwell", "3", "--budget-cap", str(BUDGET_CAP), "--log", QPC_LOG, "--no-warm-start"],
        env={**os.environ, "PYTHONPATH": os.getcwd()})
    plan = ([("interactive", i, args.think_int) for i in range(args.interactive)]
            + [("batch", i, 0.0) for i in range(args.batch)]
            + [("background", i, 0.0) for i in range(args.background)])
    rows = _run_load(plan, args.warmup + args.duration, args.target)
    controller.terminate()
    try:
        controller.wait(timeout=10)
    except Exception:  # noqa: BLE001
        controller.kill()

    meas = [r for r in rows if r[1] >= args.warmup and r[0] == "interactive"]
    lat = [r[2] for r in meas]
    n = len(lat) or 1
    comp = sum(1 for r in meas if r[3] and r[2] <= INT_SLO_MS) / n
    blind = identified_from_log(QPC_LOG, backend="external_api")
    meta = {"experiment": "e15_api_blind", "backend": "external_api",
            "ground_truth_c": GROUND_TRUTH_C, "budget_cap": BUDGET_CAP,
            "blind_identified_cap": blind["settled_cap"],
            "blind_capacity_est_diag": blind["capacity_est"],
            "interactive_p99": round(_percentile(lat, 99), 1) if lat else None,
            "interactive_compliance": round(comp, 4),
            "interactive_slo_ms": INT_SLO_MS, "agents": len(plan)}
    os.makedirs("results/e15", exist_ok=True)
    json.dump(meta, open(META, "w"), indent=2)
    print(f"\n=== E15 blind (API backend) ===")
    print(f"  true concurrency (hidden):     C = {GROUND_TRUTH_C}")
    print(f"  blind identified settled cap:      {blind['settled_cap']}")
    print(f"  interactive p99 / compliance:      {meta['interactive_p99']} ms / "
          f"{comp*100:.1f}%")
    print(f"wrote {META}")


# ---- ground-truth knee sweep on external_api ----
async def _sweep_agent(client, target, stop):
    headers = {"content-type": "application/json", "X-Agent-Tier": "batch"}
    k = 0
    while not stop.is_set():
        body = {"jsonrpc": "2.0", "id": f"e15-{k}", "method": "tools/call",
                "params": {"name": "slow_api", "arguments": {"q": f"s{k}"}}}
        k += 1
        try:
            await client.post(target, json=body, headers=headers)
        except Exception:  # noqa: BLE001
            await asyncio.sleep(0.2)


async def _sweep(target, caps, agents, warm, dwell, samples):
    base = target.rsplit("/", 1)[0]
    stop = asyncio.Event()
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0),
                                 limits=httpx.Limits(max_connections=agents*2)) as client:
        await client.post(f"{base}/control/config",
                          json={"qos_enabled": True, "weights": {"interactive": 16, "batch": 1, "background": 1}})
        tasks = [asyncio.create_task(_sweep_agent(client, target, stop)) for _ in range(agents)]
        await asyncio.sleep(warm)
        out = []
        for cap in caps:
            await client.post(f"{base}/control/config", json={"caps": {"external_api": cap}})
            await asyncio.sleep(dwell)
            xs = []
            for _ in range(samples):
                st = (await client.get(f"{base}/control/state", params={"window_s": 2.0})).json()
                xs.append((st.get("per_backend") or {}).get("external_api", {}).get("rate_rps", 0.0))
                await asyncio.sleep(1.0)
            x = round(statistics.median(xs), 2)
            out.append((cap, x)); print(f"  cap={cap:3d}   X={x:7.2f} rps")
        stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return out


def run_sweep(args) -> None:
    caps = [int(c) for c in args.caps.split(",")]
    print(f"E15 sweep — external_api admission cap over {caps} (true C={GROUND_TRUTH_C})")
    rows = asyncio.run(_sweep(args.target, caps, args.agents, args.warm, args.dwell, args.samples))
    os.makedirs("results/e15", exist_ok=True)
    with open(CSV, "w") as fh:
        fh.write("cap,x_rps\n")
        for cap, x in rows:
            fh.write(f"{cap},{x}\n")
    knee = _knee(rows)
    print(f"wrote {CSV}   swept_knee={knee}")
    # fold the swept knee into the meta if the blind pass already ran
    if os.path.exists(META):
        m = json.load(open(META)); m["swept_knee"] = knee; m["xput_by_cap"] = rows
        json.dump(m, open(META, "w"), indent=2)


def report() -> None:
    if not os.path.exists(META):
        print("no results/e15/e15_api_blind.meta.json — run --blind first"); return
    m = json.load(open(META))
    ident = m.get("blind_identified_cap"); knee = m.get("swept_knee")
    print("\n=== E15 — blind capacity identification on a RATE-LIMITED API ===")
    print(f"  backend: bounded-concurrency HTTP API (rate limit, not a pool)")
    print(f"  true concurrency (hidden):        C = {m['ground_truth_c']}")
    print(f"  controller's only hint (budget):      {m['budget_cap']}")
    print(f"  independent swept knee X(cap):    C ~ {knee}")
    print(f"  BLIND settled/enforced cap:           {ident}   <- the identification")
    print(f"  interactive p99 / compliance:         {m['interactive_p99']} ms / "
          f"{m['interactive_compliance']*100:.0f}%")
    if ident:
        err = abs(ident - m['ground_truth_c']) / m['ground_truth_c'] * 100
        sign = "conservative undershoot, SLO-safe" if ident <= m['ground_truth_c'] else "overshoot"
        print(f"  identified vs ground truth:           {err:.0f}% ({sign})")


def main() -> None:
    p = argparse.ArgumentParser(description="E15 — blind capacity ID on a rate-limited API")
    p.add_argument("--blind", action="store_true")
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--report", action="store_true")
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--interactive", type=int, default=6)
    p.add_argument("--batch", type=int, default=44)
    p.add_argument("--background", type=int, default=6)
    p.add_argument("--think-int", type=float, default=120.0)
    p.add_argument("--warmup", type=float, default=15.0)
    p.add_argument("--duration", type=float, default=25.0)
    p.add_argument("--caps", default="1,2,3,4,5,6,7,8,10,12,16")
    p.add_argument("--agents", type=int, default=40)
    p.add_argument("--warm", type=float, default=4.0)
    p.add_argument("--dwell", type=float, default=3.0)
    p.add_argument("--samples", type=int, default=3)
    a = p.parse_args()
    if a.blind:
        run_blind(a)
    if a.sweep:
        run_sweep(a)
    if a.report or not (a.blind or a.sweep):
        report()


if __name__ == "__main__":
    main()
