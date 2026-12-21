"""
E6 — queueing-model validation (Gate G3, plan figure F3/F5).

Validates the closed queueing-network model (control.qnetwork_model) against the REAL
backend. Uses a clean, single-tool, closed-loop workload so the model's single-station
assumption holds: every agent repeatedly calls ONE tool (default db_query_complex, which
goes through the bounded Postgres pool) with a fixed think time Z, for a sweep of agent
counts N. One OS process per agent (avoids the single-event-loop client artifact).

Calibration: c = pool size (known), Z = imposed think time (known), S = measured mean
per-call latency at N=1 (uncontended, so R(1) = S). Then predict R(N) for every N and
report MAPE (mean abs. % error) vs measured mean. Gate G3 target: MAPE <= 20%.

    python -m experiments.e6_model_validation --target http://127.0.0.1:8000/mcp \
        --tool db_query_complex --c 8 --think-ms 50 --calls 40 --ns 1,2,4,8,12,16,24,32,48,64
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time

import httpx

from control import qnetwork_model


def _worker(agent_id: int, tool: str, calls: int, think_ms: float, target: str, q, barrier) -> None:
    lat: list[float] = []
    try:
        async def run() -> None:
            import asyncio
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                         limits=httpx.Limits(max_connections=4)) as client:
                try:
                    barrier.wait(timeout=30)
                except Exception:  # noqa: BLE001
                    pass
                for k in range(calls):
                    body = {"jsonrpc": "2.0", "id": f"{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": tool, "arguments": {"q": f"a{agent_id}c{k}"}}}
                    t0 = time.perf_counter()
                    try:
                        await client.post(target, json=body, headers={"X-Agent-Tier": "batch"})
                    except Exception:  # noqa: BLE001
                        pass
                    lat.append((time.perf_counter() - t0) * 1000.0)
                    if think_ms:
                        await asyncio.sleep(think_ms / 1000.0)
        import asyncio
        asyncio.run(run())
    finally:
        q.put(lat)


def _measure(n: int, tool: str, calls: int, think_ms: float, target: str) -> list[float]:
    ctx = mp.get_context("spawn")
    q: mp.Queue = ctx.Queue()
    barrier = ctx.Barrier(n)
    procs = [ctx.Process(target=_worker, args=(i, tool, calls, think_ms, target, q, barrier), daemon=True)
             for i in range(n)]
    for p in procs:
        p.start()
    lat: list[float] = []
    for _ in range(n):
        lat.extend(q.get())
    for p in procs:
        p.join(timeout=10)
    return lat


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def main() -> None:
    p = argparse.ArgumentParser(description="E6 queueing-model validation (Gate G3)")
    p.add_argument("--target", default="http://127.0.0.1:8000/mcp")
    p.add_argument("--tool", default="db_query_complex")
    p.add_argument("--c", type=int, default=8, help="backend capacity (pool size)")
    p.add_argument("--think-ms", type=float, default=50.0)
    p.add_argument("--calls", type=int, default=40)
    p.add_argument("--ns", default="1,2,4,8,12,16,24,32,48,64")
    args = p.parse_args()
    ns = [int(x) for x in args.ns.split(",")]

    # Warm up + calibrate S from N=1 (uncontended -> R(1) = S).
    warm = _measure(1, args.tool, max(20, args.calls), args.think_ms, args.target)
    S = _mean(warm)
    knee = qnetwork_model.knee(args.c, S, args.think_ms)
    print(f"\n=== E6 model validation: tool={args.tool} c={args.c} Z={args.think_ms}ms ===")
    print(f"calibrated S (mean latency @N=1) = {S:.1f} ms   predicted knee N* = {knee:.1f} agents\n")
    print(f"{'N':>5}{'measured R':>13}{'predicted R':>13}{'abs % err':>11}")

    errs = []
    rows: list[tuple[int, float, float]] = []
    for n in ns:
        meas = _mean(_measure(n, args.tool, args.calls, args.think_ms, args.target))
        pred = qnetwork_model.predict(n, args.c, S, args.think_ms).response_ms
        err = abs(meas - pred) / meas * 100 if meas else float("nan")
        errs.append(err)
        rows.append((n, meas, pred))
        flag = "  <- knee" if abs(n - knee) <= max(2, 0.15 * knee) else ""
        print(f"{n:>5}{meas:>11.1f}ms{pred:>11.1f}ms{err:>10.1f}%{flag}")

    mape = sum(errs) / len(errs)
    print(f"\nMAPE = {mape:.1f}%   GATE G3: {'PASS (<=20%)' if mape <= 20 else 'FAIL (>20%) — report correction factor'}")

    # Persist for the paper figure (F3, model vs measured).
    import json
    os.makedirs("results/e06", exist_ok=True)
    with open("results/e06/e6_model.csv", "w") as fh:
        fh.write("n,measured_ms,predicted_ms\n")
        for n, me, pr in rows:
            fh.write(f"{n},{me:.3f},{pr:.3f}\n")
    with open("results/e06/e6_model.meta.json", "w") as fh:
        json.dump({"tool": args.tool, "c": args.c, "think_ms": args.think_ms,
                   "S_ms": round(S, 3), "knee": round(knee, 2), "mape": round(mape, 2)}, fh, indent=2)
    print(f"wrote results/e06/e6_model.csv + .meta.json")


if __name__ == "__main__":
    main()
