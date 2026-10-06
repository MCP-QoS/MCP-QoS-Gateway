"""Work units and background load (docs/17 §2).

A decision's work unit = config.WORK_UNIT_CALLS concurrent calls through the real proxy, so
a single LLM choice puts load the backend can feel. Background load = one OS process per
worker group, closed-loop, so the client never becomes the bottleneck (the same rationale as
load_generator/mp_runner.py).
"""
from __future__ import annotations

import asyncio
import multiprocessing as mp
import time
from dataclasses import dataclass

import httpx

from experiments.pilot import config


def _body(tool: str, call_id: str) -> dict:
    return {"jsonrpc": "2.0", "id": call_id, "method": "tools/call",
            "params": {"name": tool, "arguments": {"q": call_id}}}


@dataclass
class WorkUnitResult:
    tool: str
    wall_ms: float                 # batch start -> last call done (what the agent observes)
    call_ms: list[float]
    ok: list[bool]

    @property
    def n_ok(self) -> int:
        return sum(self.ok)


async def run_work_unit(client: httpx.AsyncClient, proxy: str, tool: str, tag: str,
                        tier: str = "interactive") -> WorkUnitResult:
    headers = {"X-Agent-Tier": tier}

    async def one(i: int) -> tuple[float, bool]:
        t = time.perf_counter()
        try:
            r = await client.post(f"{proxy}/mcp", json=_body(tool, f"{tag}-{i}"), headers=headers)
            ok = r.status_code == 200 and "error" not in r.json()
        except (httpx.HTTPError, ValueError):
            ok = False
        return (time.perf_counter() - t) * 1000.0, ok

    t0 = time.perf_counter()
    res = await asyncio.gather(*[one(i) for i in range(config.WORK_UNIT_CALLS)])
    return WorkUnitResult(tool, (time.perf_counter() - t0) * 1000.0,
                          [round(m, 3) for m, _ in res], [ok for _, ok in res])


# ── background load ───────────────────────────────────────────────────────────

def _bg_worker(proxy: str, tool: str, loops: int, stop, counts) -> None:
    async def loop(k: int, client: httpx.AsyncClient) -> tuple[int, int]:
        n = errs = 0
        while not stop.is_set():
            try:
                r = await client.post(f"{proxy}/mcp", json=_body(tool, f"bg{k}-{n}"),
                                      headers={"X-Agent-Tier": "background"})
                if r.status_code != 200 or "error" in r.json():
                    errs += 1
            except (httpx.HTTPError, ValueError):
                errs += 1
            n += 1
        return n, errs

    async def main() -> None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                     limits=httpx.Limits(max_connections=loops)) as client:
            res = await asyncio.gather(*[loop(k, client) for k in range(loops)])
        counts.put((tool, sum(r[0] for r in res), sum(r[1] for r in res)))

    asyncio.run(main())


class BackgroundLoad:
    """`with BackgroundLoad(proxy, {"slow_api": 24}):` — N closed-loop callers per tool,
    spread over processes of at most 8 coroutine loops each."""

    PER_PROC = 8

    def __init__(self, proxy: str, callers: dict[str, int]) -> None:
        self.proxy, self.callers = proxy, {t: n for t, n in callers.items() if n > 0}
        self._ctx = mp.get_context("spawn")
        self._stop = self._ctx.Event()
        self._counts = self._ctx.Queue()
        self._procs: list = []
        self.totals: dict[str, tuple[int, int]] = {}

    def __enter__(self) -> "BackgroundLoad":
        for tool, n in self.callers.items():
            while n > 0:
                k = min(self.PER_PROC, n)
                p = self._ctx.Process(target=_bg_worker,
                                      args=(self.proxy, tool, k, self._stop, self._counts), daemon=True)
                p.start()
                self._procs.append(p)
                n -= k
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        for _ in self._procs:
            try:
                tool, n, errs = self._counts.get(timeout=90)
                a, b = self.totals.get(tool, (0, 0))
                self.totals[tool] = (a + n, b + errs)
            except Exception:  # noqa: BLE001 -- a worker that died just reports nothing
                pass
        for p in self._procs:
            p.join(timeout=10)
            if p.is_alive():
                p.terminate()
