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
import time

import httpx

from load_generator.runner import _agent, _percentile

SLO = {"interactive": 150.0, "batch": 500.0, "background": None}
TARGET_COMPLIANCE = {"interactive": 0.99, "batch": 0.95}


async def main_async(args) -> None:
    results: list = []  # (agent_id, tier, tool, latency_ms, ok)
    plan = ([("interactive", i) for i in range(args.interactive)]
            + [("batch", i) for i in range(args.batch)]
            + [("background", i) for i in range(args.background)])
    total_agents = len(plan)

    limits = httpx.Limits(max_connections=max(128, total_agents * 2))
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), limits=limits) as client:
        t0 = time.perf_counter()
        tasks = [asyncio.create_task(_agent(aid, tier, args.calls, args.target, client, results))
                 for tier, aid in plan]
        await asyncio.gather(*tasks)
        wall = time.perf_counter() - t0

    print(f"\n=== E4 [{args.label}]  agents: {args.interactive}i/{args.batch}b/{args.background}bg "
          f"calls/agent={args.calls}  wall={wall:.1f}s ===")
    header = f"{'tier':<12}{'reqs':>6}{'ok%':>7}{'p50':>8}{'p95':>9}{'p99':>9}{'SLO target':>13}{'compliance':>12}"
    print(header)
    for tier in ("interactive", "batch", "background"):
        lat = [r[3] for r in results if r[1] == tier]
        oks = [r for r in results if r[1] == tier and r[4]]
        n = len(lat)
        if n == 0:
            continue
        p50, p95, p99 = _percentile(lat, 50), _percentile(lat, 95), _percentile(lat, 99)
        tau = SLO[tier]
        if tau is not None:
            within = sum(1 for x in lat if x <= tau) / n
            tgt = TARGET_COMPLIANCE[tier]
            comp = f"{within*100:5.1f}% {'PASS' if within>=tgt else 'FAIL'}"
            slo = f"<= {tau:.0f}ms"
        else:
            comp = f"{n/wall:.0f} req/s"
            slo = "best-effort"
        print(f"{tier:<12}{n:>6}{len(oks)/n*100:>6.0f}%{p50:>8.0f}{p95:>9.0f}{p99:>9.0f}{slo:>13}{comp:>12}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--target", default="http://127.0.0.1:8000/mcp")
    p.add_argument("--interactive", type=int, default=8)
    p.add_argument("--batch", type=int, default=28)
    p.add_argument("--background", type=int, default=28)
    p.add_argument("--calls", type=int, default=12)
    p.add_argument("--label", default="run")
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
