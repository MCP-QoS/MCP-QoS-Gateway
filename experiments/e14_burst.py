"""
E14 — bursty background load (addresses the "elastic and bursty" motivation, M8).

Every other measured experiment holds a fixed closed-loop population. This one instead makes
the load bursty in time: a steady interactive+batch base runs for the whole window, and a
BURST of extra background agents joins for a sub-window [burst_start, burst_start+burst_dur)
and then leaves --- the "a background/cron flood arrives and stalls the interactive tier"
scenario from the introduction. We report the interactive tail INSIDE the burst window versus
OUTSIDE it, under a given policy, so the metric is the transient the burst induces rather than
a steady-state average.

Run against an already-running proxy (see scripts/run_e14.sh, which brings up the stack and
runs baseline then qpc):

    python -m experiments.e14_burst --policy qpc --target http://127.0.0.1:8010/mcp \
        --interactive 6 --batch 10 --burst-bg 40 --duration 40 --burst-start 15 --burst-dur 12
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time

import httpx

SLO_MS = 150.0   # interactive target


def _worker(agent_id: int, tier: str, target: str, start_s: float, stop_s: float,
            q, barrier) -> None:
    """Closed-loop agent active only during [start_s, stop_s) of the shared clock."""
    import asyncio

    from load_generator.profiles import PROFILES
    from load_generator.runner import _pick_tool

    profile = PROFILES[tier]
    rows: list = []
    try:
        async def run() -> None:
            headers = {"content-type": "application/json", "X-Agent-Tier": tier}
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                         limits=httpx.Limits(max_connections=4)) as client:
                try:
                    barrier.wait(timeout=60)
                except Exception:  # noqa: BLE001
                    pass
                t0 = time.perf_counter()
                if start_s > 0:
                    await asyncio.sleep(start_s)
                k = 0
                while (t_rel := time.perf_counter() - t0) < stop_s:
                    tool = _pick_tool(profile.tool_mix)
                    body = {"jsonrpc": "2.0", "id": f"{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": tool, "arguments": {"q": f"a{agent_id}c{k}"}}}
                    k += 1
                    tc = time.perf_counter()
                    ok = False
                    try:
                        resp = await client.post(target, json=body, headers=headers)
                        ok = resp.status_code == 200 and "error" not in resp.json()
                    except Exception:  # noqa: BLE001
                        ok = False
                    lat_ms = (time.perf_counter() - tc) * 1000.0
                    rows.append((tier, round(t_rel, 2), round(lat_ms, 3), ok))
                    if profile.inter_call_delay_ms:
                        await asyncio.sleep(profile.inter_call_delay_ms / 1000.0)
        asyncio.run(run())
    finally:
        q.put(rows)


def _percentile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    i = min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))
    return s[i]


def run(args) -> None:
    ctx = mp.get_context("spawn")
    q: mp.Queue = ctx.Queue()
    dur = args.duration
    b0, b1 = args.burst_start, args.burst_start + args.burst_dur
    # steady base: interactive + batch for the whole window; burst: background only in [b0,b1).
    plan = [("interactive", i, 0.0, dur) for i in range(args.interactive)]
    plan += [("batch", i, 0.0, dur) for i in range(args.batch)]
    plan += [("background", i, b0, b1) for i in range(args.burst_bg)]
    barrier = ctx.Barrier(len(plan))
    procs = [ctx.Process(target=_worker, args=(aid, tier, args.target, s, e, q, barrier),
                         daemon=True) for tier, aid, s, e in plan]
    for p in procs:
        p.start()
    rows: list = []
    for _ in plan:
        rows.extend(q.get())
    for p in procs:
        p.join(timeout=5)

    inter = [r for r in rows if r[0] == "interactive"]
    in_burst = [r[2] for r in inter if b0 <= r[1] < b1]
    out_burst = [r[2] for r in inter if r[1] < b0 or r[1] >= b1]

    def _stats(lat: list[float]) -> dict:
        n = len(lat)
        comp = sum(1 for x in lat if x <= SLO_MS) / n if n else 0.0
        return {"n": n, "p99": round(_percentile(lat, 99), 1),
                "p50": round(_percentile(lat, 50), 1), "compliance": round(comp, 4)}

    res = {"policy": args.policy, "burst_bg": args.burst_bg,
           "burst_window_s": [b0, b1], "duration_s": dur,
           "interactive_in_burst": _stats(in_burst),
           "interactive_out_burst": _stats(out_burst)}
    os.makedirs("results/e14", exist_ok=True)
    out = f"results/e14/e14_burst_{args.policy}.json"
    json.dump(res, open(out, "w"), indent=2)
    ib, ob = res["interactive_in_burst"], res["interactive_out_burst"]
    print(f"\n=== E14 burst [{args.policy}]  bg-burst={args.burst_bg} in [{b0:.0f},{b1:.0f}]s ===")
    print(f"  interactive OUTSIDE burst: p99={ob['p99']}ms  compliance={ob['compliance']*100:.1f}%  (n={ob['n']})")
    print(f"  interactive INSIDE  burst: p99={ib['p99']}ms  compliance={ib['compliance']*100:.1f}%  (n={ib['n']})")
    print(f"  wrote {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="E14 — bursty background load (M8)")
    ap.add_argument("--policy", default="baseline")
    ap.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    ap.add_argument("--interactive", type=int, default=6)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--burst-bg", type=int, default=40)
    ap.add_argument("--duration", type=float, default=40.0)
    ap.add_argument("--burst-start", type=float, default=15.0)
    ap.add_argument("--burst-dur", type=float, default=12.0)
    run(ap.parse_args())


if __name__ == "__main__":
    main()
