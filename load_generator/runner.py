"""
Asyncio load generator (plan section 6.9) — Phase 0 / E1 driver.

Spawns N concurrent agents, each running a session of tool calls drawn from its tier
profile, sending JSON-RPC `tools/call` to the proxy (or directly to a server). Records
per-call latency/success to CSV and prints a p50/p95/p99 summary. This is the E1
characterization driver; mixed-tier runs and the cross-layer harness come in Phase 4.

Examples:
    python -m load_generator.runner --n 1 --calls 5 --target http://127.0.0.1:8000/mcp
    python -m load_generator.runner --n 20 --tier interactive --target http://127.0.0.1:8000/mcp --out results/e01/e1_n20.csv
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import random
import time

import httpx

from load_generator.profiles import PROFILES


def _pick_tool(tool_mix: dict[str, float]) -> str:
    r = random.random()
    cum = 0.0
    for tool, p in tool_mix.items():
        cum += p
        if r <= cum:
            return tool
    return next(iter(tool_mix))


async def _agent(agent_id: int, tier: str, calls: int, target: str,
                 client: httpx.AsyncClient, results: list) -> None:
    profile = PROFILES[tier]
    headers = {"content-type": "application/json", "X-Agent-Tier": tier}
    for k in range(calls):
        tool = _pick_tool(profile.tool_mix)
        body = {
            "jsonrpc": "2.0", "id": f"{agent_id}-{k}",
            "method": "tools/call",
            "params": {"name": tool, "arguments": {"q": f"agent{agent_id}-call{k}"}},
        }
        t0 = time.perf_counter()
        ok = False
        try:
            resp = await client.post(target, json=body, headers=headers)
            ok = resp.status_code == 200 and "error" not in resp.json()
        except Exception:
            ok = False
        latency_ms = (time.perf_counter() - t0) * 1000.0
        results.append((agent_id, tier, tool, round(latency_ms, 3), ok))
        if profile.inter_call_delay_ms:
            await asyncio.sleep(profile.inter_call_delay_ms / 1000.0)


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    idx = min(len(s) - 1, int(round((q / 100.0) * (len(s) - 1))))
    return s[idx]


async def main_async(args) -> None:
    results: list = []
    limits = httpx.Limits(max_connections=max(64, args.n * 2))
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0), limits=limits) as client:
        t0 = time.perf_counter()
        tasks = [
            asyncio.create_task(_agent(i, args.tier, args.calls, args.target, client, results))
            for i in range(args.n)
        ]
        await asyncio.gather(*tasks)
        wall = time.perf_counter() - t0

    lat = [r[3] for r in results]
    ok = [r for r in results if r[4]]
    print(f"\n=== load summary (N={args.n}, tier={args.tier}, calls/agent={args.calls}) ===")
    print(f"requests      : {len(results)}  ok={len(ok)}  fail={len(results)-len(ok)}")
    print(f"wall time     : {wall:.2f}s   throughput={len(results)/wall:.1f} req/s")
    print(f"latency p50   : {_percentile(lat,50):.1f} ms")
    print(f"latency p95   : {_percentile(lat,95):.1f} ms")
    print(f"latency p99   : {_percentile(lat,99):.1f} ms")

    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["agent_id", "tier", "tool", "latency_ms", "ok"])
            w.writerows(results)
        print(f"wrote         : {args.out}")


def main() -> None:
    p = argparse.ArgumentParser(description="MCP-QoS load generator (E1 driver)")
    p.add_argument("--n", type=int, default=1, help="concurrent agents")
    p.add_argument("--calls", type=int, default=5, help="tool calls per agent")
    p.add_argument("--tier", default="interactive", choices=list(PROFILES.keys()))
    p.add_argument("--target", default="http://127.0.0.1:8000/mcp", help="proxy or server /mcp URL")
    p.add_argument("--out", default="", help="CSV output path (optional)")
    args = p.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
