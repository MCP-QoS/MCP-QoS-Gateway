"""
E4 — mixed-tier QoS comparison (the core thesis demonstration, Phase 2 slice).

Spawns interactive + batch + background agents CONCURRENTLY against one proxy + shared
backend, then reports per-tier p50/p95/p99 and SLO compliance. Run it twice — once with
the proxy in baseline mode (QOS_ENABLED=0) and once in QoS mode (QOS_ENABLED=1) — to
test whether WFQ + backend-aware admission protects interactive P99 under the cliff while
batch/background absorb the delay.

    python -m experiments.e4_qos_compare --target http://127.0.0.1:8000/mcp \
        --interactive 8 --batch 28 --background 28 --calls 12 --label baseline

SLO targets (plan section 7.1): interactive p99 <= 150ms @ 99%; batch p99 <= 500ms @ 95%.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import time

import httpx

from load_generator.runner import _agent, _percentile

SLO = {"interactive": 150.0, "batch": 500.0, "background": None}
TARGET_COMPLIANCE = {"interactive": 0.99, "batch": 0.95}


async def _probe_proxy(target: str) -> dict:
    """Record the proxy's actual QoS mode so the saved run is self-documenting."""
    health = target.rsplit("/", 1)[0] + "/healthz"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as c:
            return (await c.get(health)).json()
    except Exception:  # noqa: BLE001 -- proxy may not expose /healthz; record nothing
        return {}


async def main_async(args) -> None:
    results: list = []  # (agent_id, tier, tool, latency_ms, ok)
    plan = ([("interactive", i) for i in range(args.interactive)]
            + [("batch", i) for i in range(args.batch)]
            + [("background", i) for i in range(args.background)])
    total_agents = len(plan)

    proxy_health = await _probe_proxy(args.target)

    if args.multiprocess:
        # One OS process per agent -> the client is no longer a single-event-loop bottleneck,
        # so client-side end-to-end latency reflects the proxy/server/backend, not the load gen.
        from load_generator.mp_runner import run_agents_multiprocess
        t0 = time.perf_counter()
        results = run_agents_multiprocess(plan, args.calls, args.target)
        wall = time.perf_counter() - t0
    else:
        limits = httpx.Limits(max_connections=max(128, total_agents * 2))
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), limits=limits) as client:
            t0 = time.perf_counter()
            tasks = [asyncio.create_task(_agent(aid, tier, args.calls, args.target, client, results))
                     for tier, aid in plan]
            await asyncio.gather(*tasks)
            wall = time.perf_counter() - t0

    execution = "multiprocess" if args.multiprocess else "single_loop"
    print(f"\n=== E4 [{args.label}]  agents: {args.interactive}i/{args.batch}b/{args.background}bg "
          f"calls/agent={args.calls}  exec={execution}  wall={wall:.1f}s  "
          f"proxy_qos={proxy_health.get('qos_enabled')} ===")
    header = f"{'tier':<12}{'reqs':>6}{'ok%':>7}{'p50':>8}{'p95':>9}{'p99':>9}{'SLO target':>13}{'compliance':>12}"
    print(header)
    per_tier: dict[str, dict] = {}
    for tier in ("interactive", "batch", "background"):
        lat = [r[3] for r in results if r[1] == tier]
        oks = [r for r in results if r[1] == tier and r[4]]
        n = len(lat)
        if n == 0:
            continue
        p50, p95, p99 = _percentile(lat, 50), _percentile(lat, 95), _percentile(lat, 99)
        tau = SLO[tier]
        entry = {"n": n, "ok_pct": round(len(oks) / n * 100, 1),
                 "p50": round(p50, 1), "p95": round(p95, 1), "p99": round(p99, 1),
                 "slo_target_ms": tau, "throughput_rps": round(n / wall, 1)}
        if tau is not None:
            within = sum(1 for x in lat if x <= tau) / n
            tgt = TARGET_COMPLIANCE[tier]
            entry["compliance_pct"] = round(within * 100, 1)
            entry["pass"] = within >= tgt
            comp = f"{within*100:5.1f}% {'PASS' if within>=tgt else 'FAIL'}"
            slo = f"<= {tau:.0f}ms"
        else:
            comp = f"{n/wall:.0f} req/s"
            slo = "best-effort"
        per_tier[tier] = entry
        print(f"{tier:<12}{n:>6}{len(oks)/n*100:>6.0f}%{p50:>8.0f}{p95:>9.0f}{p99:>9.0f}{slo:>13}{comp:>12}")

    # Persist the client-side per-call metric (the headline number) + run metadata so the
    # result is reproducible from disk rather than living only in this terminal.
    out = args.out or f"results/e04/e4_{args.label}.csv"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["agent_id", "tier", "tool", "latency_ms", "ok"])
        w.writerows(results)
    meta = {
        "label": args.label, "target": args.target, "execution": execution,
        "proxy_health": proxy_health,
        "agents": {"interactive": args.interactive, "batch": args.batch,
                   "background": args.background, "total": total_agents},
        "calls_per_agent": args.calls, "total_requests": len(results),
        "wall_s": round(wall, 2), "throughput_rps": round(len(results) / wall, 1),
        "per_tier": per_tier,
    }
    meta_path = out.rsplit(".csv", 1)[0] + ".meta.json"
    with open(meta_path, "w") as fh:
        json.dump(meta, fh, indent=2)
    print(f"wrote         : {out}  +  {meta_path}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--target", default="http://127.0.0.1:8000/mcp")
    p.add_argument("--interactive", type=int, default=8)
    p.add_argument("--batch", type=int, default=28)
    p.add_argument("--background", type=int, default=28)
    p.add_argument("--calls", type=int, default=12)
    p.add_argument("--label", default="run")
    p.add_argument("--out", default="", help="CSV path (default results/e04/e4_<label>.csv)")
    p.add_argument("--multiprocess", action="store_true",
                   help="run one OS process per agent (avoids single-event-loop client bottleneck)")
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
