"""
E9 — adaptation under distribution shift (C-D, plan E7/F7, Gate G6) — Phase 6 (stretch).

Tests whether the QPC controller HOLDS the interactive SLO across a mid-run capacity shift
where a STATIC config — the one that was optimal before the shift — drops it.

Timeline (one policy per run), all traffic on the `slow_api` / external_api backend:

    [ warmup ][ ===== phase 1: C = c_hi ===== | SHIFT | ===== phase 2: C = c_lo ===== ]
      dropped   static config is well matched     ↑        static now over-admits into a
      (qpc                                    stub C       smaller backend; the queue moves
       converges)                            c_hi→c_lo     INSIDE the backend (FIFO, mixed
                                                           tiers) and interactive suffers

The shift is a real capacity change: `backends/api_stub` resizes its concurrency C at
runtime (a rate limit tightening / a replica dying). A static admission cap tuned for c_hi
over-admits into c_lo; the QPC controller detects the throughput drop at its settled cap,
re-identifies, and pulls the cap to c_lo so WFQ at the proxy keeps protecting interactive.

Two policies:
    static   qos on, weights 8/5/1, external_api cap = c_hi  (the phase-1 optimum, frozen)
    qpc      the controller adapts caps online

Gate G6: QPC holds the interactive SLO in phase 2 where the static config drops it.
A settle window after the shift is discarded (adaptation transient); the point is the
post-adaptation steady state, with convergence reported separately from the log.

    python -m experiments.e9_shift --policy qpc --c-hi 8 --c-lo 2
    python -m experiments.e9_shift --report
"""
from __future__ import annotations

import argparse
import glob
import json
import multiprocessing as mp
import os
import subprocess
import sys
import threading
import time

import httpx

from load_generator.runner import _percentile

INT_SLO_MS = 300.0        # slow_api is an ~80ms backend; 300ms = "not swamped by contention"
INT_TARGET = 0.95
WEIGHTS = {"interactive": 8, "batch": 5, "background": 1}


def _worker(agent_id: int, tier: str, think_ms: float, duration_s: float, target: str,
            q, barrier) -> None:
    """One closed-loop agent hammering slow_api; rows carry the call start offset t_rel."""
    import asyncio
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
                k = 0
                while (t_rel := time.perf_counter() - t0) < duration_s:
                    body = {"jsonrpc": "2.0", "id": f"{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": "slow_api", "arguments": {"q": f"a{agent_id}"}}}
                    k += 1
                    tc = time.perf_counter()
                    ok = False
                    try:
                        r = await client.post(target, json=body, headers=headers)
                        ok = r.status_code == 200 and "error" not in r.json()
                    except Exception:  # noqa: BLE001
                        ok = False
                    rows.append((agent_id, tier, round(t_rel, 2),
                                 round((time.perf_counter() - tc) * 1000.0, 3), ok))
                    if think_ms:
                        await asyncio.sleep(think_ms / 1000.0)
        asyncio.run(run())
    finally:
        q.put(rows)


def _run_load(plan, duration_s, target) -> list[tuple]:
    ctx = mp.get_context("spawn")
    q: mp.Queue = ctx.Queue()
    barrier = ctx.Barrier(len(plan))
    procs = [ctx.Process(target=_worker, args=(aid, tier, think, duration_s, target, q, barrier),
                         daemon=True) for tier, aid, think in plan]
    for p in procs:
        p.start()
    rows: list = []
    for _ in plan:
        rows.extend(q.get())
    for p in procs:
        p.join(timeout=10)
    return rows


def _plan(args):
    return ([("interactive", i, args.think_int) for i in range(args.interactive)]
            + [("background", i, args.think_bg) for i in range(args.background)])


def _phase_stats(rows, tier, lo, hi):
    lat = [r[3] for r in rows if r[1] == tier and lo <= r[2] < hi]
    if not lat:
        return None
    n = len(lat)
    comp = sum(1 for r in rows if r[1] == tier and lo <= r[2] < hi and r[4] and r[3] <= INT_SLO_MS) / n
    return {"n": n, "p50": round(_percentile(lat, 50), 1), "p95": round(_percentile(lat, 95), 1),
            "p99": round(_percentile(lat, 99), 1), "compliance": round(comp, 4),
            "pass": comp >= INT_TARGET}


def run_one(args) -> None:
    base = args.target.rsplit("/", 1)[0]
    stub = args.stub
    controller = None

    with httpx.Client(timeout=httpx.Timeout(10.0)) as c:
        c.post(f"{stub}/admin/concurrency", json={"value": args.c_hi})     # start at c_hi
        if args.policy == "static":
            c.post(f"{base}/control/config", json={
                "qos_enabled": True, "weights": WEIGHTS,
                "caps": {"external_api": args.c_hi}})                       # phase-1 optimum, frozen
        else:  # qpc
            c.post(f"{base}/control/config", json={"qos_enabled": True, "weights": WEIGHTS,
                                                   "caps": {"external_api": args.c_hi}})
            controller = subprocess.Popen(
                [sys.executable, "-m", "control.qpc_controller", "--proxy", base,
                 "--interval", "1.0", "--dwell", "3", "--log", "results/e09/qpc_log_shift.jsonl",
                 "--no-warm-start"],
                env={**os.environ, "PYTHONPATH": os.getcwd()})

    shift_at = args.warmup + args.phase1
    total = shift_at + args.phase2

    def injector() -> None:
        time.sleep(shift_at)
        with httpx.Client(timeout=httpx.Timeout(10.0)) as c:
            c.post(f"{stub}/admin/concurrency", json={"value": args.c_lo})  # THE SHIFT
        print(f"  [t={shift_at:.0f}s] capacity shift: external_api C {args.c_hi} -> {args.c_lo}")

    th = threading.Thread(target=injector, daemon=True)
    th.start()
    rows = _run_load(_plan(args), total, args.target)
    th.join(timeout=1)
    if controller is not None:
        controller.terminate(); controller.wait(timeout=10)

    # Phase windows (drop warmup, and a settle gap after the shift for adaptation).
    p1 = _phase_stats(rows, "interactive", args.warmup, shift_at)
    p2 = _phase_stats(rows, "interactive", shift_at + args.settle, total)
    print(f"\n=== E9 [{args.policy}]  {args.interactive}i/{args.background}bg  "
          f"C {args.c_hi}->{args.c_lo}  phases {args.phase1}s/{args.phase2}s ===")
    for label, s in (("phase1 (C=%d)" % args.c_hi, p1), ("phase2 (C=%d)" % args.c_lo, p2)):
        if s:
            print(f"  interactive {label:<14} p99={s['p99']:>7}ms  compliance={s['compliance']*100:5.1f}% "
                  f"{'PASS' if s['pass'] else 'FAIL'}")

    out = f"results/e09/e9_{args.policy}"
    os.makedirs("results/e09", exist_ok=True)
    with open(out + ".csv", "w") as fh:
        fh.write("agent_id,tier,t_rel_s,latency_ms,ok\n")
        for r in rows:
            fh.write(",".join(str(x) for x in r) + "\n")
    with open(out + ".meta.json", "w") as fh:
        json.dump({"policy": args.policy, "c_hi": args.c_hi, "c_lo": args.c_lo,
                   "warmup": args.warmup, "phase1_s": args.phase1, "phase2_s": args.phase2,
                   "settle": args.settle, "shift_at_s": shift_at,
                   "interactive_slo_ms": INT_SLO_MS,
                   "phase1": p1, "phase2": p2}, fh, indent=2)
    print(f"wrote {out}.csv + .meta.json")


def report() -> None:
    metas = {json.load(open(p))["policy"]: json.load(open(p))
             for p in sorted(glob.glob("results/e09/e9_*.meta.json"))}
    if not metas:
        print("no results/e09/e9_*.meta.json — run the policies first (make e9)")
        return
    print("\n=== E9 / F7 — interactive SLO across a mid-run capacity shift ===")
    print(f"{'policy':<10}{'phase1 p99':>12}{'phase1 SLO':>12}{'phase2 p99':>12}{'phase2 SLO':>12}")
    for pol in ("static", "qpc"):
        m = metas.get(pol)
        if not m:
            continue
        p1, p2 = m.get("phase1") or {}, m.get("phase2") or {}
        print(f"{pol:<10}{p1.get('p99','?'):>10}ms{p1.get('compliance',0)*100:>11.0f}%"
              f"{p2.get('p99','?'):>10}ms{p2.get('compliance',0)*100:>11.0f}%")

    st, qp = metas.get("static"), metas.get("qpc")
    if st and qp:
        st2 = (st.get("phase2") or {}); qp2 = (qp.get("phase2") or {})
        holds = qp2.get("pass") and not st2.get("pass")
        print(f"\nGATE G6 (QPC holds interactive SLO where static drops it under shift): "
              f"{'PASS' if holds else 'FAIL' }")
        if holds:
            print(f"  after the shift, static interactive p99={st2.get('p99')}ms "
                  f"({st2.get('compliance',0)*100:.0f}%, FAIL) while QPC re-identified capacity and "
                  f"held p99={qp2.get('p99')}ms ({qp2.get('compliance',0)*100:.0f}%, PASS)")


def main() -> None:
    p = argparse.ArgumentParser(description="E9 adaptation under shift (Gate G6)")
    p.add_argument("--report", action="store_true")
    p.add_argument("--policy", choices=["static", "qpc"], default="static")
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--stub", default="http://127.0.0.1:8002")
    p.add_argument("--interactive", type=int, default=4)
    p.add_argument("--background", type=int, default=24)
    p.add_argument("--think-int", type=float, default=200.0)
    p.add_argument("--think-bg", type=float, default=5.0)
    p.add_argument("--c-hi", type=int, default=8)
    p.add_argument("--c-lo", type=int, default=2)
    p.add_argument("--warmup", type=float, default=22.0,
                   help="dropped; long enough for the initial capacity probe to settle")
    p.add_argument("--phase1", type=float, default=15.0)
    p.add_argument("--phase2", type=float, default=28.0)
    p.add_argument("--settle", type=float, default=15.0, help="post-shift adaptation window dropped")
    args = p.parse_args()
    if args.report:
        report()
    else:
        run_one(args)


if __name__ == "__main__":
    main()
