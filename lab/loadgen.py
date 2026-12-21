"""
Lab load generator — mixed-tier closed-loop load for the Research Lab canvas.

One asyncio process driving N agents per tier against the proxy, using the same tier
profiles (tool mix + think time) as the experiments. This is the *interactive* load
source for the Research Lab canvas: moderate rates, lives as a child of the lab server,
stops when the Stop button kills it (or when --duration elapses). For measured
experiments the multi-process generators stay authoritative (one OS process per agent);
at lab rates a single event loop is nowhere near its own knee, so the visualization is
faithful.

The load is closed-loop: you set the number of concurrent agents per tier and the
achieved request rate emerges from each tier's think time. Patterns shape *when* agents
are active — they do not fake an open-loop arrival process:

    steady  all agents active for the whole run
    ramp    agents come online linearly over the first half of the run, then hold
    burst   ~30% of agents run steady; the rest surge on a duty cycle (4s on / 12s period)

    python -m lab.loadgen --interactive 4 --batch 12 --background 12 \
        --pattern ramp --duration 60 --seed 42 --target http://127.0.0.1:8010/mcp
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import math
import random
import time

import httpx

from load_generator.profiles import PROFILES
from load_generator.runner import _pick_tool

# Burst pattern: one surge every BURST_PERIOD_S seconds, lasting BURST_ON_S; burst
# agents idle the rest of the cycle. Baseline agents (below) run steady throughout.
BURST_PERIOD_S = 12.0
BURST_ON_S = 4.0
BURST_BASELINE_FRAC = 0.3


async def _agent(client: httpx.AsyncClient, tier: str, agent_id: int, target: str, *,
                 start_at: float, deadline: float | None, is_burst: bool) -> None:
    profile = PROFILES[tier]
    headers = {"content-type": "application/json", "X-Agent-Tier": tier}
    # Ramp/stagger: hold this agent offline until its scheduled start time.
    delay = start_at - time.monotonic()
    if delay > 0:
        await asyncio.sleep(delay)
    for k in itertools.count():
        now = time.monotonic()
        if deadline is not None and now >= deadline:
            return
        # Burst agents only fire inside the on-window of each duty cycle.
        if is_burst and ((now - start_at) % BURST_PERIOD_S) >= BURST_ON_S:
            await asyncio.sleep(0.25)
            continue
        tool = _pick_tool(profile.tool_mix)
        body = {"jsonrpc": "2.0", "id": f"lab-{agent_id}-{k}", "method": "tools/call",
                "params": {"name": tool, "arguments": {"q": f"lab{agent_id}"}}}
        try:
            await client.post(target, json=body, headers=headers)
        except Exception:  # noqa: BLE001 -- proxy restarting is a normal lab event
            await asyncio.sleep(1.0)
        if profile.inter_call_delay_ms:
            await asyncio.sleep(profile.inter_call_delay_ms / 1000.0)


def _plan(counts: dict[str, int], pattern: str, t0: float, ramp_window: float):
    """Assign each agent a start time and burst flag according to the pattern."""
    specs: list[tuple[str, int, float, bool]] = []  # (tier, agent_id, start_at, is_burst)
    for tier, n in counts.items():
        if n <= 0:
            continue
        baseline = math.ceil(n * BURST_BASELINE_FRAC) if pattern == "burst" else n
        for i in range(n):
            if pattern == "ramp":
                specs.append((tier, i, t0 + ramp_window * (i / max(1, n)), False))
            elif pattern == "burst":
                specs.append((tier, i, t0, i >= baseline))
            else:  # steady
                specs.append((tier, i, t0, False))
    return specs


async def main_async(args) -> None:
    if args.seed is not None:
        random.seed(args.seed)

    counts = {"interactive": args.interactive, "batch": args.batch, "background": args.background}
    t0 = time.monotonic()
    duration = args.duration if args.duration and args.duration > 0 else 0.0
    deadline = t0 + duration if duration else None
    ramp_window = (duration * 0.5) if duration else 30.0

    specs = _plan(counts, args.pattern, t0, ramp_window)
    limits = httpx.Limits(max_connections=max(64, len(specs) * 2))
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0), limits=limits) as client:
        tasks = [
            _agent(client, tier, aid, args.target,
                   start_at=start_at, deadline=deadline, is_burst=is_burst)
            for (tier, aid, start_at, is_burst) in specs
        ]
        gathered = asyncio.gather(*tasks)
        if deadline is not None:
            # Agents self-terminate at the deadline; this is a hard backstop in case one
            # is stuck in a long request when the clock runs out.
            try:
                await asyncio.wait_for(gathered, timeout=duration + 5.0)
            except asyncio.TimeoutError:
                gathered.cancel()
        else:
            await gathered


def main() -> None:
    p = argparse.ArgumentParser(description="lab closed-loop load generator")
    p.add_argument("--interactive", type=int, default=4)
    p.add_argument("--batch", type=int, default=12)
    p.add_argument("--background", type=int, default=12)
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--seed", type=int, default=None, help="seed tool selection for reproducibility")
    p.add_argument("--duration", type=float, default=0.0, help="seconds; 0 = run until killed")
    p.add_argument("--pattern", choices=["steady", "ramp", "burst"], default="steady")
    try:
        asyncio.run(main_async(p.parse_args()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
