"""Replay recorded sessions with many simulated agents, to find where the backend overloads.

Closed loop: each agent waits for its calls, then thinks for the *recorded* gap before the next
turn. Agents start a new random session as soon as one ends (no idle time between tasks), so a
given agent count is the most demand that many such agents can create. No QoS layer is involved.
Populations: "light" agents replay the light suite only; "mixed" is half light, half heavy.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics as st
import time
from collections import defaultdict
from pathlib import Path

import httpx

from experiments.agent_trace.record import result_text, rpc
from experiments.agent_trace.summarize import load

SLO_MS = 150.0      # the paper's interactive target
LOST_MS = 30_000.0  # a call that never got an answer is scored at the gateway's timeout
Step = tuple[float, list[tuple[str, dict, str]]]


def compile_session(events: list[dict], fs_root: str) -> tuple[list[Step], float]:
    """Return ([(gap before turn, calls issued together)], think time after the last call)."""
    old = events[0]["fs_root"]
    turns: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        if e["event"] == "tool_call" and e["sent"]:
            turns[e["turn"]].append(e)
    steps: list[Step] = []
    last = 0.0
    for _, calls in sorted(turns.items()):
        calls.sort(key=lambda c: c["index"])
        steps.append((min(c["gap_s"] for c in calls),
                      [(c["tool"], {k: v.replace(old, fs_root) if isinstance(v, str) else v
                                    for k, v in c["args"].items()}, c["backend"]) for c in calls]))
        last = max(c["t_start"] + c["latency_s"] for c in calls)
    return steps, events[-1]["duration_s"] - last


async def agent(client: httpx.AsyncClient, url: str, kind: str, sessions: list, rng: random.Random,
                t0: float, stop: float, rows: list[dict]) -> None:
    first = True
    while True:
        steps, tail = rng.choice(sessions)
        begin = rng.randrange(len(steps) + 1) if first else 0      # join mid-session at random
        for k, (gap, calls) in enumerate(steps[begin:]):
            await asyncio.sleep(gap * (rng.random() if first and k == 0 else 1))
            first = False

            async def one(tool: str, args: dict, backend: str) -> None:
                s = time.perf_counter()
                try:
                    _, err = result_text(await rpc(client, url, "tools/call",
                                                   {"name": tool, "arguments": args}))
                    row = {"latency_ms": 1000 * (time.perf_counter() - s), "error": err}
                except httpx.HTTPError as ex:     # lost, timed out or failed by the gateway: a miss, not retried
                    row = {"latency_ms": max(LOST_MS, 1000 * (time.perf_counter() - s)), "error": True,
                           "lost": repr(ex)}
                rows.append({"kind": kind, "tool": tool, "backend": backend, "t": s - t0, **row})
            if time.perf_counter() - t0 >= stop:
                return
            await asyncio.gather(*(one(*c) for c in calls))
        await asyncio.sleep(tail * (rng.random() if first else 1))
        first = False
        if time.perf_counter() - t0 >= stop:
            return


def pct(v: list[float], q: float) -> float | None:
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * len(v)))], 1) if v else None


def stats(rows: list[dict], warmup: float, stop: float) -> dict:
    out: dict = {}
    for kind in ("light", "heavy"):
        # Assigned by send time, so slow calls finishing after the window still count.
        v = [r["latency_ms"] for r in rows if r["kind"] == kind and r["backend"] == "postgres"
             and warmup <= r["t"] < stop]
        if v:
            out[kind] = {"n": len(v), "per_s": round(len(v) / (stop - warmup), 2),
                         "p50": round(st.median(v), 1), "p99": pct(v, .99), "max": round(max(v), 1),
                         "slo_pct": round(100 * sum(x <= SLO_MS for x in v) / len(v), 1)}
    return out


async def main_async(a: argparse.Namespace) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    pools = {k: [c for c in (compile_session(s, a.fs_root) for s in load(Path(p))) if c[0]]
             for k, p in (("light", a.light), ("heavy", a.heavy))}
    plan = [(r, pop, n) for r in range(a.reps) for pop, ns in
            (("light", a.light_agents), ("mixed", a.agents)) for n in ns]
    random.Random(a.seed).shuffle(plan)
    stop = a.warmup + a.duration
    (out / "plan.json").write_text(json.dumps({**vars(a), "plan": plan}, indent=1))
    limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
    for rep, pop, n in plan:
        rows: list[dict] = []
        async with httpx.AsyncClient(limits=limits) as client:
            t0 = time.perf_counter()
            kinds = ["heavy" if pop == "mixed" and i % 2 else "light" for i in range(n)]
            await asyncio.gather(*(agent(client, a.bridge, k, pools[k],
                                         random.Random(f"{a.seed}:{rep}:{pop}:{n}:{i}"), t0, stop, rows)
                                   for i, k in enumerate(kinds)))
        name = f"{pop}_n{n}_r{rep}"
        (out / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(name, json.dumps(stats(rows, a.warmup, stop)), flush=True)


def main() -> None:
    ints = lambda s: [int(x) for x in s.split(",")]  # noqa: E731
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", required=True)
    p.add_argument("--light", required=True, help="recorded light run")
    p.add_argument("--heavy", required=True, help="recorded heavy run")
    p.add_argument("--fs-root", required=True)
    p.add_argument("--bridge", default="http://127.0.0.1:8021/mcp")
    p.add_argument("--agents", type=ints, default=[2, 10, 20, 40, 80, 160])
    p.add_argument("--light-agents", type=ints, default=[160])
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--warmup", type=float, default=15)
    p.add_argument("--duration", type=float, default=45)
    p.add_argument("--seed", type=int, default=18)
    asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    main()
