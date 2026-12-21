"""
E13 — mechanism ablation (RQ8). Which parts of MCP-QoS carry the result?

We hold one workload fixed and enable one mechanism at a time, measuring the interactive
tier's tail latency and SLO compliance at each rung:

    A0  No QoS                     enforcement off (first-come-first-served forwarding)
    OP  Opaque limiter             a payload-agnostic connection limiter: the SAME fixed
                                   admission cap as the static config, but NO tier
                                   prioritization (equal weights) and no online capacity
                                   identification — a faithful stand-in for what a service
                                   mesh / L7 proxy can enforce without reading payloads
    A1  Scheduling only (WFQ)      weighted-fair scheduling on, admission caps ~infinite
    A2  WFQ + Admission            scheduling on, per-backend cap at the pool size (static)

A1 isolates scheduling (P1) from admission (P2): with no cap the surplus still queues inside
the backend, so WFQ only reorders the tiny proxy-side queue while the dominant backend queue
is untouched. A2 adds the cap that keeps that queue at the proxy (P2). OP shows that, given
the *same* good cap, a payload-agnostic limiter protects interactive about as well as WFQ —
so the load-bearing mechanism is admission, and what distinguishes MCP-QoS from an opaque
limiter is identifying that cap *online*, not the enforcement mechanism itself.

The adaptive controller is deliberately NOT a rung here: a short ablation window would charge
its one-time probing transient against steady state. Its adaptive value (identifying the cap
with no foreknowledge) is quantified on the longer, warmup-excluded runs of E7/E11/E12.

Runs `--reps` repetitions and aggregates mean +/- 95% CI (Student-t) per rung. Reuses the
E7 load generator and scorer so the metrics are identical.

    # proxy up on :8010 -> reference server; local Postgres for real contention
    python -m experiments.e13_ablation --target http://127.0.0.1:8010/mcp --pool 4 --reps 5
    python -m experiments.e13_ablation --report
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time

import httpx

from experiments.e7_qpc_vs_static import run_timed_load, _score

WEIGHTS = {"interactive": 8.0, "batch": 5.0, "background": 1.0}
CSV = "results/e13/e13_ablation.csv"
META = "results/e13/e13_ablation.meta.json"


EQUAL = {"interactive": 1.0, "batch": 1.0, "background": 1.0}


def _ladder(pool: int) -> list[tuple[str, str, dict | None]]:
    big = 100000  # admission never binds -> isolates scheduling from admission
    return [
        ("A0", "No QoS", {"qos_enabled": False}),
        # Opaque connection limiter (payload-agnostic, e.g. a service mesh): a fixed
        # admission cap but NO tier prioritization (equal weights) and no online capacity
        # identification. Given the same good cap as Static, so the only differences from
        # MCP-QoS are semantics + online id.
        ("OP", "Opaque limiter", {"qos_enabled": True, "weights": EQUAL,
                                  "caps": {"postgres": pool, "external_api": 8}}),
        ("A1", "Scheduling only (WFQ)", {"qos_enabled": True, "weights": WEIGHTS,
                                         "caps": {"postgres": big, "external_api": big}}),
        ("A2", "WFQ + Admission", {"qos_enabled": True, "weights": WEIGHTS,
                                   "caps": {"postgres": pool, "external_api": 8}}),
        # The adaptive controller (finding this cap online, no foreknowledge) is deliberately
        # NOT a rung: a short ablation window would charge its one-time probing transient
        # against steady state. Its adaptive value is evaluated on the longer, warmup-excluded
        # runs of E7/E11/E12 instead.
    ]


def _plan(interactive: int, batch: int, background: int) -> list[tuple[str, int]]:
    plan: list[tuple[str, int]] = []
    aid = 0
    for tier, n in (("interactive", interactive), ("batch", batch), ("background", background)):
        for _ in range(n):
            plan.append((tier, aid)); aid += 1
    return plan


def _one_pass(args, base: str, plan) -> dict[str, dict]:
    """Run the full ladder once; return code -> {p99, compliance, J, batch_p99}."""
    out: dict[str, dict] = {}
    for code, label, cfg in _ladder(args.pool):
        with httpx.Client(timeout=httpx.Timeout(10.0)) as client:
            client.post(f"{base}/control/config", json=cfg)
        time.sleep(0.5)
        rows = run_timed_load(plan, args.warmup + args.duration, args.target)
        measured = [r for r in rows if r[3] >= args.warmup]
        per_tier, J = _score(measured)
        it = per_tier.get("interactive", {})
        out[code] = {"p99": it.get("p99"), "compliance": it.get("compliance"),
                     "batch_p99": per_tier.get("batch", {}).get("p99"), "J": J}
    return out


def _ci95(xs: list[float]) -> tuple[float, float, float]:
    """Mean and Student-t 95% half-width; returns (mean, lo, hi)."""
    n = len(xs)
    m = sum(xs) / n
    if n < 2:
        return m, m, m
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    # t_{0.975, n-1} for small n (table); fall back to 1.96 for large n.
    tcrit = {1: 12.71, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
             7: 2.365, 8: 2.306, 9: 2.262}.get(n - 1, 1.96)
    h = tcrit * sd / math.sqrt(n)
    return m, m - h, m + h


def run(args) -> None:
    base = args.target.rsplit("/", 1)[0]
    plan = _plan(args.interactive, args.batch, args.background)
    ladder = _ladder(args.pool)
    per_rung: dict[str, dict[str, list]] = {c: {"p99": [], "compliance": [], "J": []}
                                            for c, _, _ in ladder}
    for rep in range(args.reps):
        print(f"-- rep {rep + 1}/{args.reps} --")
        res = _one_pass(args, base, plan)
        for code in per_rung:
            per_rung[code]["p99"].append(res[code]["p99"])
            per_rung[code]["compliance"].append(res[code]["compliance"])
            per_rung[code]["J"].append(res[code]["J"])
            print(f"   {code}  p99={res[code]['p99']} ms  compliance={res[code]['compliance']}")

    rows = []
    for code, label, _ in ladder:
        m, lo, hi = _ci95(per_rung[code]["p99"])
        cm, clo, chi = _ci95(per_rung[code]["compliance"])
        lo = max(0.0, lo)                       # latency is non-negative
        clo, chi = max(0.0, clo), min(1.0, chi)  # compliance is a proportion in [0,1]
        rows.append({"code": code, "label": label,
                     "p99_mean": round(m, 1), "p99_lo": round(lo, 1), "p99_hi": round(hi, 1),
                     "compliance_mean": round(cm, 4), "compliance_lo": round(clo, 4),
                     "J_mean": round(sum(per_rung[code]["J"]) / args.reps, 4),
                     "p99_reps": per_rung[code]["p99"],
                     "compliance_reps": per_rung[code]["compliance"]})

    os.makedirs("results/e13", exist_ok=True)
    with open(CSV, "w") as fh:
        fh.write("code,label,p99_mean,p99_lo,p99_hi,compliance_mean,J_mean\n")
        for r in rows:
            fh.write(f"{r['code']},{r['label']},{r['p99_mean']},{r['p99_lo']},{r['p99_hi']},"
                     f"{r['compliance_mean']},{r['J_mean']}\n")
    with open(META, "w") as fh:
        json.dump({"pool": args.pool, "reps": args.reps, "interactive": args.interactive,
                   "batch": args.batch, "background": args.background,
                   "warmup_s": args.warmup, "duration_s": args.duration, "rows": rows}, fh, indent=2)
    report()
    print(f"\nwrote {CSV} + {META}  ({args.reps} reps)")


def report() -> None:
    if not os.path.exists(CSV):
        print("no e13_ablation.csv — run the ablation first"); return
    print("\n=== E13 — mechanism ablation, interactive tier (mean [95% CI] over reps) ===")
    print(f"{'rung':>4}  {'configuration':24s}{'p99 (ms)':>20}{'compliance':>12}{'J':>7}")
    for ln in open(CSV).readlines()[1:]:
        code, label, m, lo, hi, comp, J = ln.strip().split(",")
        ci = f"{float(m):.0f} [{float(lo):.0f},{float(hi):.0f}]"
        print(f"{code:>4}  {label:24s}{ci:>20}{float(comp)*100:>11.0f}%{J:>7}")


def main() -> None:
    ap = argparse.ArgumentParser(description="E13 — mechanism ablation (RQ8)")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--target", default="http://127.0.0.1:8010/mcp")
    ap.add_argument("--pool", type=int, default=4, help="backend pool size in effect")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--interactive", type=int, default=6)
    ap.add_argument("--batch", type=int, default=44)
    ap.add_argument("--background", type=int, default=6)
    ap.add_argument("--warmup", type=float, default=5.0)
    ap.add_argument("--duration", type=float, default=15.0)
    a = ap.parse_args()
    if a.report:
        report()
    else:
        run(a)


if __name__ == "__main__":
    main()
