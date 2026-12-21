"""
E12 — blind backend-capacity identification on a REAL MCP server (extends E11).

The headline claim (C-A) is that the QoS Placement Controller identifies each backend's
real concurrency *online, by probing*, with no prior knowledge. E11 showed MCP-QoS working
in front of the official filesystem + postgres MCP servers — but there the Postgres pool was
one we configured. E12 removes that: the ground-truth limit is the off-the-shelf
`@modelcontextprotocol/server-postgres`'s own pool, which builds `new pg.Pool({connectionString})`
with no `max`, so node-pg's default `max=10` governs. We never tell the controller this.

Two independent measurements:

  * sweep (this file): drive a saturating batch `pg_sleep` load through the proxy and, for a
    FINE grid of per-backend admission caps, set the postgres cap and measure the backend
    throughput X(cap) from /control/state. Below the real pool the gate binds and X rises
    ~linearly with cap; at/above the pool the real backend binds and X flattens — so the KNEE
    of X(cap) is the real effective concurrency c (independent of node-pg's documented default).

  * blind probe (control/qpc_controller, run by the E11 qpc policy): descends the cap from
    budget_cap=32 and settles at the smallest lossless cap, writing capacity_est to
    results/e11/qpc_log_e11.jsonl. `report` compares that BLIND estimate to the swept knee.

    # stack up (scripts/run_e12.sh brings up PG + bridge + real servers + proxy):
    python -m experiments.e12_blind_id --sweep --target http://127.0.0.1:8010/mcp
    python -m experiments.e12_blind_id --report
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics

import httpx

# The real server pools at node-pg's default (max=10), unconfigured by us. Overridable if a
# future server version changes the default.
GROUND_TRUTH_C = int(os.environ.get("E12_GROUND_TRUTH", "10"))
KNEE_DROP = 0.85          # X(cap) is "still lossless" while >= this fraction of the plateau
CSV = "results/e12/e12_knee.csv"
META = "results/e12/e12_blind_id.meta.json"
QPC_LOG = "results/e11/qpc_log_e11.jsonl"


async def _batch_agent(client: httpx.AsyncClient, target: str, stop: asyncio.Event, heavy: float) -> None:
    """One closed-loop batch agent hammering a real pooled Postgres query (holds a connection)."""
    headers = {"content-type": "application/json", "X-Agent-Tier": "batch"}
    k = 0
    while not stop.is_set():
        body = {"jsonrpc": "2.0", "id": f"e12-{k}", "method": "tools/call",
                "params": {"name": "query", "arguments": {"sql": f"SELECT pg_sleep({heavy})"}}}
        k += 1
        try:
            await client.post(target, json=body, headers=headers)
        except Exception:  # noqa: BLE001 -- proxy reconfig mid-sweep is expected
            await asyncio.sleep(0.2)


async def _sweep(target: str, caps: list[int], agents: int, heavy: float,
                 warm: float, dwell: float, samples: int) -> list[tuple[int, float]]:
    base = target.rsplit("/", 1)[0]
    stop = asyncio.Event()
    limits = httpx.Limits(max_connections=agents * 2)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0), limits=limits) as client:
        # QoS on so the postgres admission cap is the knob we sweep.
        client_cfg = {"qos_enabled": True, "weights": {"interactive": 16, "batch": 1, "background": 1}}
        await client.post(f"{base}/control/config", json=client_cfg)
        tasks = [asyncio.create_task(_batch_agent(client, target, stop, heavy)) for _ in range(agents)]
        await asyncio.sleep(warm)                                  # let the load ramp
        out: list[tuple[int, float]] = []
        for cap in caps:
            await client.post(f"{base}/control/config", json={"caps": {"postgres": cap}})
            await asyncio.sleep(dwell)                             # let X(cap) stabilise
            xs = []
            for _ in range(samples):
                st = (await client.get(f"{base}/control/state", params={"window_s": 2.0})).json()
                xs.append((st.get("per_backend") or {}).get("postgres", {}).get("rate_rps", 0.0))
                await asyncio.sleep(1.0)
            x = round(statistics.median(xs), 2)
            out.append((cap, x))
            print(f"  cap={cap:3d}   X={x:7.2f} rps")
        stop.set()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return out


def _knee(rows: list[tuple[int, float]]) -> int | None:
    """Smallest cap whose throughput is within KNEE_DROP of the plateau (max X) — the knee."""
    if not rows:
        return None
    xmax = max(x for _, x in rows)
    if xmax <= 0:
        return None
    for cap, x in sorted(rows):
        if x >= KNEE_DROP * xmax:
            return cap
    return max(c for c, _ in rows)


def identified_from_log(path: str = QPC_LOG, backend: str = "postgres") -> dict:
    """The controller's BLIND estimate: last settled cap + capacity_est from the QPC log."""
    settled, cap_est, xput = None, None, {}
    if not os.path.exists(path):
        return {"settled_cap": None, "capacity_est": None, "xput_by_cap": {}}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            est = (r.get("estimates") or {}).get("backends", {}).get(backend, {})
            pr = (r.get("probe") or {}).get(backend, {})
            if pr.get("phase") == "settled" and pr.get("cap"):
                settled = pr["cap"]
            if est.get("capacity_est"):
                cap_est = est["capacity_est"]
            if est.get("xput_by_cap"):
                xput = est["xput_by_cap"]
    return {"settled_cap": settled, "capacity_est": cap_est, "xput_by_cap": xput}


def _rows_from_csv() -> list[tuple[int, float]]:
    rows: list[tuple[int, float]] = []
    if os.path.exists(CSV):
        with open(CSV) as fh:
            next(fh, None)
            rows = [(int(a), float(b)) for a, b in (ln.strip().split(",") for ln in fh if "," in ln)]
    return rows


def _write_meta(rows: list[tuple[int, float]], heavy: float, agents: int) -> dict:
    knee = _knee(rows)
    blind = identified_from_log()
    # The IDENTIFIED capacity is the probe's actuated *settled cap* — the smallest lossless cap
    # it enforces (stable across runs). estimator.capacity_est() is a secondary diagnostic that
    # flips at its 0.80 ratio threshold when the true knee falls between grid points, so it is
    # recorded but NOT used as the headline number.
    meta = {"experiment": "e12_blind_id", "real_mcp": True, "backend": "postgres",
            "ground_truth_c": GROUND_TRUTH_C, "swept_knee": knee,
            "blind_identified_cap": blind["settled_cap"],
            "blind_capacity_est_diag": blind["capacity_est"],
            "heavy_sec": heavy, "agents": agents, "xput_by_cap": rows}
    os.makedirs("results/e12", exist_ok=True)
    with open(META, "w") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def run_sweep(args) -> None:
    caps = [int(c) for c in args.caps.split(",")]
    print(f"E12 sweep — postgres admission cap over {caps} (ground truth c={GROUND_TRUTH_C})")
    rows = asyncio.run(_sweep(args.target, caps, args.agents, args.heavy, args.warm, args.dwell, args.samples))
    os.makedirs("results/e12", exist_ok=True)
    with open(CSV, "w") as fh:
        fh.write("cap,x_rps\n")
        for cap, x in rows:
            fh.write(f"{cap},{x}\n")
    meta = _write_meta(rows, args.heavy, args.agents)
    print(f"wrote {CSV} + {META}   swept_knee={meta['swept_knee']}  "
          f"blind_identified_cap={meta['blind_identified_cap']}")


def rebuild() -> None:
    """Recompute the meta from existing csv + qpc log (no stack needed)."""
    meta = _write_meta(_rows_from_csv(), 0.1, 0)
    print(f"rebuilt {META}: swept_knee={meta['swept_knee']} "
          f"blind_identified_cap={meta['blind_identified_cap']}")


def report() -> None:
    rows = _rows_from_csv()
    knee = _knee(rows)
    blind = identified_from_log()
    ident = blind["settled_cap"]
    print("\n=== E12 — blind capacity identification on a REAL MCP server ===")
    print(f"  server: official @modelcontextprotocol/server-postgres (node-pg default pool)")
    print(f"  ground truth (unconfigured pool):            c = {GROUND_TRUTH_C}")
    print(f"  controller's only hint (budget_cap):             32")
    print(f"  independent swept knee X(cap):               c ~ {knee}")
    print(f"  BLIND probe — settled/enforced cap:              {ident}   <- the identification")
    print(f"  (secondary estimator.capacity_est diagnostic:    {blind['capacity_est']})")
    if ident:
        err = abs(ident - GROUND_TRUTH_C) / GROUND_TRUTH_C * 100
        sign = "conservative undershoot, SLO-safe" if ident <= GROUND_TRUTH_C else "overshoot"
        print(f"  identified vs ground truth:                      {err:.0f}% ({sign})")
    if rows:
        xmax = max(x for _, x in rows) or 1.0
        print("\n  X(cap) knee:")
        for cap, x in sorted(rows):
            bar = "#" * int(round(x / xmax * 34))
            mark = "  <- blind pick" if cap == ident else (
                   "  <- ground truth" if cap == GROUND_TRUTH_C else "")
            print(f"    cap={cap:>3}  X={x:7.2f} rps  {bar}{mark}")


def main() -> None:
    p = argparse.ArgumentParser(description="E12 — blind capacity identification on real MCP servers")
    p.add_argument("--sweep", action="store_true", help="run the fine-grained cap sweep (needs the stack up)")
    p.add_argument("--rebuild", action="store_true", help="recompute meta from existing csv + qpc log (no stack)")
    p.add_argument("--report", action="store_true")
    p.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    p.add_argument("--caps", default="1,2,3,4,5,6,7,8,9,10,11,12,14,16")
    p.add_argument("--agents", type=int, default=40, help="saturating batch agents")
    p.add_argument("--heavy", type=float, default=0.1, help="pg_sleep seconds per batch call")
    p.add_argument("--warm", type=float, default=4.0)
    p.add_argument("--dwell", type=float, default=3.0, help="seconds to stabilise per cap")
    p.add_argument("--samples", type=int, default=3)
    a = p.parse_args()
    if a.sweep:
        run_sweep(a)
    if a.rebuild:
        rebuild()
    if a.report or not (a.sweep or a.rebuild):
        report()


if __name__ == "__main__":
    main()
