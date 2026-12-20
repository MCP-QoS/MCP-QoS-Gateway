"""
E11 — MCP-QoS in front of REAL, off-the-shelf MCP servers (external validity).

The MCP-QoS proxy fronts a stdio↔HTTP bridge (backends/mcp_bridge) that multiplexes the
official **filesystem** and **postgres** MCP servers over the real MCP protocol; the postgres
server hits a real local Postgres. Tiers issue real tool calls:

    interactive  light `query` (SELECT ...) + small read_text_file   — latency-critical
    batch        long `query` (holds a pooled connection ~0.3s)      — saturates the pool
    background   list_directory / read_text_file (fs backend)        — best-effort

Baseline (QoS off) floods the pool and the interactive p99 collapses; QoS (WFQ + per-backend
admission on `postgres`) protects interactive — the same mechanism as E4/E7, now demonstrated
on real MCP infrastructure. Honest scope: the *workload* is a reproducible closed loop (one OS
process per agent), not a live agent framework.

    python -m experiments.e11_real_mcp --policy baseline --target http://127.0.0.1:8010/mcp
    python -m experiments.e11_real_mcp --policy qos      --target http://127.0.0.1:8010/mcp
    python -m experiments.e11_real_mcp --report
"""
from __future__ import annotations

import argparse
import glob
import json
import multiprocessing as mp
import os
import time

import httpx

from load_generator.runner import _percentile

SLO = {"interactive": 150.0, "batch": 2000.0, "background": 2000.0}
TARGET = {"interactive": 0.99, "batch": 0.95, "background": None}
VALUE = {"interactive": 1.0, "batch": 0.6, "background": 0.2}

POLICIES: dict[str, dict | None] = {
    "baseline": {"qos_enabled": False},
    "qos": {"qos_enabled": True,
            "weights": {"interactive": 16, "batch": 1, "background": 1},
            "caps": {"postgres": 8, "fs": 32}},
    "qpc": None,   # controller owns the config
}

# Per-tier real-tool mix (pseudo-name, weight) + inter-call think delay (ms).
MIX = {
    "interactive": ([("query_light", 0.8), ("read_text_file", 0.2)], 400),
    "batch":       ([("query_heavy", 1.0)], 10),
    "background":  ([("list_directory", 0.5), ("read_text_file", 0.5)], 20),
}


def _pick(mix):
    import random
    r = random.random()
    acc = 0.0
    for name, w in mix:
        acc += w
        if r <= acc:
            return name
    return mix[-1][0]


def _build_call(pseudo: str, k: int, fs_dir: str, files: list[str], heavy_sec: float):
    """Map a pseudo-tool to a REAL (tool_name, arguments) pair for the real MCP servers.

    The batch tier's "heavy" call models a long-running query that OCCUPIES a pooled Postgres
    connection for `heavy_sec` (pg_sleep is deterministic and isolates the bounded resource
    MCP-QoS actually controls — the connection pool — from CPU noise). Interactive issues a
    trivial real SELECT that must round-trip fast."""
    if pseudo == "query_light":
        return "query", {"sql": f"SELECT {k} AS v"}
    if pseudo == "query_heavy":
        return "query", {"sql": f"SELECT pg_sleep({heavy_sec})"}
    if pseudo == "read_text_file":
        return "read_text_file", {"path": files[k % len(files)] if files else os.path.join(fs_dir, "f0.txt")}
    if pseudo == "list_directory":
        return "list_directory", {"path": fs_dir}
    return "query", {"sql": "SELECT 1"}


def _plan(args) -> list[tuple[str, int]]:
    return ([("interactive", i) for i in range(args.interactive)]
            + [("batch", i) for i in range(args.batch)]
            + [("background", i) for i in range(args.background)])


def _timed_worker(agent_id: int, tier: str, duration_s: float, target: str,
                  fs_dir: str, heavy_sec: int, q, barrier) -> None:
    import asyncio
    mix, delay_ms = MIX[tier]
    files = sorted(glob.glob(os.path.join(fs_dir, "*.txt")))
    rows: list = []
    try:
        async def run() -> None:
            headers = {"content-type": "application/json", "X-Agent-Tier": tier}
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0),
                                         limits=httpx.Limits(max_connections=4)) as client:
                try:
                    barrier.wait(timeout=60)
                except Exception:  # noqa: BLE001
                    pass
                t0 = time.perf_counter()
                k = 0
                while (t_rel := time.perf_counter() - t0) < duration_s:
                    pseudo = _pick(mix)
                    tool, arguments = _build_call(pseudo, k, fs_dir, files, heavy_sec)
                    body = {"jsonrpc": "2.0", "id": f"{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": tool, "arguments": arguments}}
                    k += 1
                    tc = time.perf_counter()
                    ok = False
                    try:
                        resp = await client.post(target, json=body, headers=headers)
                        ok = resp.status_code == 200 and "error" not in resp.json()
                    except Exception:  # noqa: BLE001
                        ok = False
                    rows.append((agent_id, tier, tool, round(t_rel, 2),
                                 round((time.perf_counter() - tc) * 1000.0, 3), ok))
                    if delay_ms:
                        await asyncio.sleep(delay_ms / 1000.0)
        asyncio.run(run())
    finally:
        q.put(rows)


def run_timed_load(plan, duration_s, target, fs_dir, heavy_sec) -> list[tuple]:
    ctx = mp.get_context("spawn")
    q: mp.Queue = ctx.Queue()
    barrier = ctx.Barrier(len(plan))
    procs = [ctx.Process(target=_timed_worker,
                         args=(aid, tier, duration_s, target, fs_dir, heavy_sec, q, barrier),
                         daemon=True) for tier, aid in plan]
    for p in procs:
        p.start()
    rows: list = []
    for _ in plan:
        rows.extend(q.get())
    for p in procs:
        p.join(timeout=10)
    return rows


def _score(results, warmup_s):
    per_tier: dict[str, dict] = {}
    J = 0.0
    for tier in ("interactive", "batch", "background"):
        lat = [r[4] for r in results if r[1] == tier and r[3] >= warmup_s]
        rows = [r for r in results if r[1] == tier and r[3] >= warmup_s]
        if not lat:
            continue
        n = len(lat)
        ok = sum(1 for r in rows if r[5])
        tau = SLO[tier]
        compliance = sum(1 for r in rows if r[5] and r[4] <= tau) / n
        entry = {"n": n, "ok_frac": round(ok / n, 4),
                 "p50": round(_percentile(lat, 50), 1), "p95": round(_percentile(lat, 95), 1),
                 "p99": round(_percentile(lat, 99), 1), "slo_ms": tau,
                 "compliance": round(compliance, 4)}
        if TARGET[tier] is not None:
            entry["pass"] = compliance >= TARGET[tier]
        per_tier[tier] = entry
        J += VALUE[tier] * compliance
    return per_tier, round(J, 4)


def run_one(args) -> None:
    import subprocess
    import sys
    base = args.target.rsplit("/", 1)[0]
    controller = None
    with httpx.Client(timeout=httpx.Timeout(10.0)) as client:
        if args.policy == "qpc":
            client.post(f"{base}/control/config", json=POLICIES["qos"])
            controller = subprocess.Popen(
                [sys.executable, "-m", "control.qpc_controller", "--proxy", base,
                 "--interval", "1.0", "--dwell", "4", "--log", "results/e11/qpc_log_e11.jsonl",
                 "--no-warm-start"],
                env={**os.environ, "PYTHONPATH": os.getcwd()})
        else:
            client.post(f"{base}/control/config", json=POLICIES[args.policy])

    total = args.warmup + args.duration
    measured = run_timed_load(_plan(args), total, args.target, args.fs_dir, args.heavy_sec)

    if controller is not None:
        controller.terminate()

    state = {}
    try:
        with httpx.Client(timeout=5.0) as c:
            state = c.get(f"{base}/control/state", params={"window_s": 2.0}).json()
    except Exception:  # noqa: BLE001
        pass

    per_tier, J = _score(measured, args.warmup)

    os.makedirs("results/e11", exist_ok=True)
    out = f"results/e11/e11_{args.policy}"
    import csv
    with open(out + ".csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["agent_id", "tier", "tool", "t_rel_s", "latency_ms", "ok"])
        w.writerows(measured)
    meta = {"experiment": "e11_real_mcp", "policy": args.policy,
            "servers": ["filesystem", "postgres"], "real_mcp": True,
            "agents": {"interactive": args.interactive, "batch": args.batch, "background": args.background},
            "duration_s": args.duration, "warmup_s": args.warmup, "heavy_sec": args.heavy_sec,
            "objective_J": J, "per_tier": per_tier,
            "backends": (state.get("state") or {}).get("config", {}).get("gates")
                        or (state.get("config", {}) if isinstance(state, dict) else {})}
    with open(out + ".meta.json", "w") as fh:
        json.dump(meta, fh, indent=2)
    print(f"wrote {out}.csv + .meta.json")
    for tier, e in per_tier.items():
        flag = ("PASS" if e.get("pass") else "FAIL") if "pass" in e else "—"
        print(f"  {tier:11s} p99={e['p99']:8.1f} ms  compliance={e['compliance']*100:5.1f}%  {flag}")


def report() -> None:
    metas = {json.load(open(p))["policy"]: json.load(open(p))
             for p in sorted(glob.glob("results/e11/e11_*.meta.json"))}
    if not metas:
        print("no results/e11/e11_*.meta.json — run the policies first (make e11)"); return
    print("\n=== E11 — real MCP servers (filesystem + postgres), interactive tier ===")
    print(f"{'policy':10s} {'int p99 (ms)':>14s} {'int SLO':>10s} {'obj J':>8s}")
    for pol in ("baseline", "qos", "qpc"):
        m = metas.get(pol)
        if not m:
            continue
        it = m["per_tier"].get("interactive", {})
        flag = "PASS" if it.get("pass") else "FAIL"
        print(f"{pol:10s} {it.get('p99', float('nan')):>14.1f} "
              f"{it.get('compliance', 0)*100:>9.1f}% {m.get('objective_J', 0):>8.3f}  {flag}")


def main() -> None:
    p = argparse.ArgumentParser(description="E11 — MCP-QoS in front of real MCP servers")
    p.add_argument("--report", action="store_true")
    p.add_argument("--policy", choices=list(POLICIES), default="baseline")
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--interactive", type=int, default=8)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--background", type=int, default=8)
    p.add_argument("--duration", type=float, default=25.0)
    p.add_argument("--warmup", type=float, default=8.0)
    p.add_argument("--heavy-sec", type=float, default=0.3, dest="heavy_sec",
                   help="seconds each batch query occupies a pooled Postgres connection")
    p.add_argument("--fs-dir", default=os.environ.get("MCP_BRIDGE_FS_DIR", "/tmp/mcp_qos_fs"), dest="fs_dir")
    args = p.parse_args()
    if args.report:
        report()
    else:
        run_one(args)


if __name__ == "__main__":
    main()
