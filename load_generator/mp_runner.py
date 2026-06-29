"""
Multi-process load generator — eliminates the single-event-loop client bottleneck.

The asyncio runner (`runner.py`, used by E4) co-locates all N agents in one process and one
event loop, so under high concurrency the *client* becomes CPU/event-loop bound before the
proxy does. That inflates client-side end-to-end latency identically in baseline and QoS
modes and masks the proxy-side QoS gain (interactive proxy p99 100->25 ms) in the end-to-end
number. This runner spawns **one OS process per agent** — each with its own event loop, httpx
client, and socket stack — so the system under test (proxy -> server -> backend) is the
bottleneck, not the load generator. This is also closer to real MCP deployments, where each
client (IDE, desktop app, worker, CI) is an independent process, often on a different machine.

A process barrier releases all agents together, so the offered load is genuinely concurrent
rather than staggered by spawn latency. Returns the same
`(agent_id, tier, tool, latency_ms, ok)` tuples as `runner._agent`, so the E4 summary and
`analysis.e4_compare` consume the results unchanged.
"""
from __future__ import annotations

import asyncio
import multiprocessing as mp

import httpx

from load_generator.runner import _agent


def _worker(agent_id: int, tier: str, calls: int, target: str, q, barrier) -> None:
    """One agent, one process: own event loop + own httpx client (own socket stack)."""
    results: list = []
    try:
        async def run() -> None:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                         limits=httpx.Limits(max_connections=4)) as client:
                try:
                    barrier.wait(timeout=30)  # all agents begin issuing load together
                except Exception:  # noqa: BLE001 -- a slow/dead peer must not stall the rest
                    pass
                await _agent(agent_id, tier, calls, target, client, results)
        asyncio.run(run())
    finally:
        q.put(results)  # always report (possibly partial) so the parent never deadlocks


def run_agents_multiprocess(plan: list[tuple[str, int]], calls: int, target: str) -> list[tuple]:
    """Spawn one process per agent in `plan` (list of (tier, agent_id)); return all results.

    Blocking: starts every process, drains the result queue, then joins. The caller times
    the call for wall-clock/throughput.
    """
    ctx = mp.get_context("spawn")  # explicit: own interpreter per agent on every platform
    q: mp.Queue = ctx.Queue()
    barrier = ctx.Barrier(len(plan))
    procs = [ctx.Process(target=_worker, args=(aid, tier, calls, target, q, barrier), daemon=True)
             for tier, aid in plan]
    for p in procs:
        p.start()
    results: list = []
    for _ in plan:  # one result list per agent; drain before join to avoid feeder-thread block
        results.extend(q.get())
    for p in procs:
        p.join(timeout=10)
    return results
