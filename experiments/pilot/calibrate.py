"""Day-1 calibration (docs/17 §8): find operating points — background load per backend — where
each tool is (a) uncongested ("low") and (b) near its knee ("high"). Calibration may set
operating points only; it never changes a condition, metric, estimand or gate. No LLM is used.

For each candidate tool and background level N (closed-loop callers on that tool alone), it
measures what an agent would observe: the wall time of a work unit (10 concurrent calls), plus
call errors and background throughput. Every OTHER candidate tool is probed under the same
load too (cross-interference): congestion must be specific to the loaded backend, or switching
tools would gain an agent nothing and the pilot's premise would not hold. One warm-up unit per
probe is discarded (cold connections inflated the first reading).

    python -m experiments.pilot.calibrate              # -> results/pilot/calibration.{json,md}
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time

import httpx

from experiments.pilot import config
from experiments.pilot.executor import BackgroundLoad, run_work_unit
from experiments.pilot.stack import ROOT, Stack

OUT = os.path.join(ROOT, "results", "pilot")
KNEE_FACTOR = 3.0            # "near the knee": median work-unit wall >= 3x the uncongested one


async def _probe(proxy: str, tool: str, n: int) -> list:
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as c:
        await run_work_unit(c, proxy, tool, f"warm-{tool}")          # discarded
        return [await run_work_unit(c, proxy, tool, f"probe-{tool}-{i}") for i in range(n)]


def _summary(units) -> dict:
    walls = [u.wall_ms for u in units]
    calls = sorted(m for u in units for m in u.call_ms)
    return {"wall_ms_median": round(statistics.median(walls), 1),
            "wall_ms_max": round(max(walls), 1),
            "call_ms_p99": round(calls[min(len(calls) - 1, int(0.99 * len(calls)))], 1),
            "probe_error_frac": round(1 - sum(u.n_ok for u in units) / len(calls), 4)}


def measure(stack: Stack, tool: str, others: list[str], levels: list[int], settle_s: float,
            probes: int) -> list[dict]:
    rows = []
    for n in levels:
        with BackgroundLoad(stack.proxy, {tool: n}) as bg:
            time.sleep(settle_s)
            t0 = time.time()
            own = _summary(asyncio.run(_probe(stack.proxy, tool, probes)))
            cross = {o: _summary(asyncio.run(_probe(stack.proxy, o, probes))) for o in others}
            span = time.time() - t0
        bg_n, bg_err = bg.totals.get(tool, (0, 0))
        rows.append({"tool": tool, "bg_callers": n, **own,
                     "bg_calls": bg_n, "bg_error_frac": round(bg_err / bg_n, 4) if bg_n else 0.0,
                     "bg_rps": round(bg_n / (settle_s + span), 1),
                     "cross": {o: c["wall_ms_median"] for o, c in cross.items()}})
        xs = "  ".join(f"{o}={c['wall_ms_median']:.0f}ms" for o, c in cross.items())
        print(f"  {tool:16s} bg={n:3d}  wall median {own['wall_ms_median']:7.1f} ms  "
              f"p99 call {own['call_ms_p99']:7.1f}  err {own['probe_error_frac']:.1%}  "
              f"bg {rows[-1]['bg_rps']:6.1f} rps   | other tools: {xs}", flush=True)
    return rows


def recommend(rows: list[dict]) -> dict:
    out = {}
    for tool in sorted({r["tool"] for r in rows}):
        rs = sorted((r for r in rows if r["tool"] == tool), key=lambda r: r["bg_callers"])
        # Uncongested reference = the fastest reading among the light levels (<= 8 callers);
        # the very first no-load reading can be a cold-connection outlier.
        base = min(r["wall_ms_median"] for r in rs if r["bg_callers"] <= 8)
        knee = next((r for r in rs if r["wall_ms_median"] >= KNEE_FACTOR * base
                     and r["probe_error_frac"] < 0.01 and r["bg_error_frac"] < 0.01), None)
        out[tool] = {"uncongested_wall_ms": base,
                     "knee_bg_callers": knee["bg_callers"] if knee else None,
                     "knee_wall_ms": knee["wall_ms_median"] if knee else None,
                     "saturable": knee is not None}
    return out


def rebuild() -> dict:
    """Recompute the recommendation from saved rows (no stack needed)."""
    path = os.path.join(OUT, "calibration.json")
    meta = json.load(open(path))
    meta["recommendation"] = recommend(meta["rows"])
    _write(meta)
    return meta["recommendation"]


def _write(meta: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "calibration.json"), "w") as fh:
        json.dump(meta, fh, indent=2)
    lines = ["| loaded tool | bg callers | work-unit wall median (ms) | call p99 (ms) | errors | bg rps "
             "| other tools' wall median (ms) |", "|---|--:|--:|--:|--:|--:|---|"]
    lines += [f"| {r['tool']} | {r['bg_callers']} | {r['wall_ms_median']} | {r['call_ms_p99']} | "
              f"{r['probe_error_frac']:.2%} | {r.get('bg_rps', '')} | "
              + ", ".join(f"{o} {v}" for o, v in r.get("cross", {}).items()) + " |"
              for r in meta["rows"]]
    with open(os.path.join(OUT, "calibration.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n\n```json\n" + json.dumps(meta["recommendation"], indent=2)
                 + "\n```\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tools", default="db_query_simple,db_query_complex,slow_api")
    ap.add_argument("--levels", default="0,4,8,16,32,48,64")
    ap.add_argument("--settle", type=float, default=3.0)
    ap.add_argument("--probes", type=int, default=6)
    ap.add_argument("--pg-pool", type=int, default=8)
    ap.add_argument("--api-concurrency", type=int, default=16)
    ap.add_argument("--api-base-ms", type=float, default=80.0)
    a = ap.parse_args()
    levels = [int(x) for x in a.levels.split(",")]
    with Stack("calibration", pg_pool=a.pg_pool, api_concurrency=a.api_concurrency,
               api_base_ms=a.api_base_ms) as stack:
        rows = []
        tools = a.tools.split(",")
        for tool in tools:
            rows += measure(stack, tool, [t for t in tools if t != tool], levels, a.settle, a.probes)
        settings = stack.settings
    rec = recommend(rows)
    _write({"stack": settings, "work_unit_calls": config.WORK_UNIT_CALLS, "levels": levels,
            "settle_s": a.settle, "probes": a.probes, "knee_factor": KNEE_FACTOR,
            "rows": rows, "recommendation": rec, "ts": time.time()})
    print(json.dumps(rec, indent=2))


if __name__ == "__main__":
    main()
