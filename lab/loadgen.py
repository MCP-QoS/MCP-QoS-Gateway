"""
Lab load generator — continuous mixed-tier closed-loop load, runs until killed.

One asyncio process driving N agents per tier against the proxy, using the same tier
profiles (tool mix + think time) as the experiments. This is the *interactive* load
source for the Research Lab canvas: moderate rates, lives as a child of the lab server,
stops when the Stop button kills it. For measured experiments the multi-process
generators stay authoritative (one OS process per agent); at lab rates a single event
loop is nowhere near its own knee, so the visualization is faithful.

    python -m lab.loadgen --interactive 4 --batch 12 --background 12 \
        --target http://127.0.0.1:8010/mcp
"""
from __future__ import annotations

import argparse
import asyncio
import itertools

import httpx

from load_generator.profiles import PROFILES
from load_generator.runner import _pick_tool


async def _agent(client: httpx.AsyncClient, tier: str, agent_id: int, target: str) -> None:
    profile = PROFILES[tier]
    headers = {"content-type": "application/json", "X-Agent-Tier": tier}
    for k in itertools.count():
        tool = _pick_tool(profile.tool_mix)
        body = {"jsonrpc": "2.0", "id": f"lab-{agent_id}-{k}", "method": "tools/call",
                "params": {"name": tool, "arguments": {"q": f"lab{agent_id}"}}}
        try:
            await client.post(target, json=body, headers=headers)
        except Exception:  # noqa: BLE001 -- proxy restarting is a normal lab event
            await asyncio.sleep(1.0)
        if profile.inter_call_delay_ms:
            await asyncio.sleep(profile.inter_call_delay_ms / 1000.0)


async def main_async(args) -> None:
    plan = ([("interactive", i) for i in range(args.interactive)]
            + [("batch", i) for i in range(args.batch)]
            + [("background", i) for i in range(args.background)])
    limits = httpx.Limits(max_connections=max(64, len(plan) * 2))
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), limits=limits) as client:
        await asyncio.gather(*(_agent(client, tier, aid, args.target) for tier, aid in plan))


def main() -> None:
    p = argparse.ArgumentParser(description="lab continuous load generator")
    p.add_argument("--interactive", type=int, default=4)
    p.add_argument("--batch", type=int, default=12)
    p.add_argument("--background", type=int, default=12)
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    try:
        asyncio.run(main_async(p.parse_args()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
