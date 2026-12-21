"""
Large-scale sweeps with the validated twin (C-E, plan figure F9).

Once the simulator is calibrated and validated against the testbed (Gate G5, see
`simulator/calibrate.py`), it can explore regimes the single-node physical rig cannot
reach: thousands of concurrent agents, multiple contended backends (federation), and
cross-tenant isolation. These sweeps are the simulator's payoff — trends and knees, not
absolute claims (per the plan, use the sim for trends; anchor absolutes on the testbed).

Three sweeps:

  * ``scale_sweep``       — mixed-tier load vs agent population from 10s to 1000s; shows
                            where each tier's SLO breaks and how QoS shifts that break point.
  * ``federation_sweep``  — multiple backends of different capacity; shows the bottleneck
                            migrating between backends as load grows (CN3 at scale).
  * ``isolation_sweep``   — a noisy-neighbour tenant flooding one backend; shows whether
                            per-backend admission contains the blast radius for other tenants.

Run:  python -m simulator.sweeps [scale|federation|isolation|all]
Writes CSVs under results/ for plotting; prints compact tables.
"""
from __future__ import annotations

import csv
import os
import sys

from simulator.des_model import BackendSpec, SimConfig, TierSpec, run_sim, summarize

# Mixed-tier template (mirrors load_generator/profiles.py at the shape level).
SLO = {"interactive": 150.0, "batch": 500.0, "background": 2000.0}
WEIGHTS = {"interactive": 8.0, "batch": 5.0, "background": 1.0}


def _mixed_tiers(scale: int, qos_backends: list[str]) -> list[TierSpec]:
    """Interactive:batch:background = 1:3.5:3.5 by count, scaled by `scale`."""
    i = max(1, round(scale * 0.125))
    b = max(1, round(scale * 0.4375))
    bg = max(1, round(scale * 0.4375))
    pg = qos_backends[0]
    return [
        TierSpec("interactive", i, think_ms=500, weight=WEIGHTS["interactive"],
                 mix={"fs": 0.4, pg: 0.6}, slo_ms=SLO["interactive"]),
        TierSpec("batch", b, think_ms=10, weight=WEIGHTS["batch"],
                 mix={pg: 1.0}, slo_ms=SLO["batch"]),
        TierSpec("background", bg, think_ms=5, weight=WEIGHTS["background"],
                 mix={pg: 0.5, "external_api": 0.5}, slo_ms=SLO["background"]),
    ]


def _write_csv(path: str, header: list[str], rows: list[list]) -> None:
    os.makedirs("results/simulation", exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    print(f"wrote {path}")


def scale_sweep(populations=(50, 100, 250, 500, 1000, 2000), qos: bool = True,
                horizon_s: float = 30.0) -> None:
    """Mixed-tier SLO compliance vs total agent population, well past the rig's reach."""
    print(f"\n=== scale sweep (qos={qos}) — interactive-SLO compliance vs population ===")
    print(f"{'agents':>8}{'int p99':>10}{'int SLO':>9}{'batch p99':>11}{'batch SLO':>11}"
          f"{'pg util':>9}")
    rows = []
    backends = [
        BackendSpec("postgres", pool_size=16, service_ms=20.0, service_cv=0.4),
        BackendSpec("external_api", pool_size=8, service_ms=80.0, service_cv=0.25),
        BackendSpec("fs", pool_size=256, service_ms=4.0, service_cv=0.2),
    ]
    for pop in populations:
        cfg = SimConfig(
            backends=backends, tiers=_mixed_tiers(pop, ["postgres"]),
            qos_enabled=qos, caps={"postgres": 16, "external_api": 8} if qos else {},
            horizon_s=horizon_s, warmup_s=8.0, seed=1)
        s = summarize(run_sim(cfg), cfg)
        it, ba = s["per_tier"].get("interactive", {}), s["per_tier"].get("batch", {})
        util = s["per_backend"].get("postgres", {}).get("utilization", 0)
        print(f"{pop:>8}{it.get('p99_ms',0):>9.0f}ms{it.get('compliance',0)*100:>8.0f}%"
              f"{ba.get('p99_ms',0):>10.0f}ms{ba.get('compliance',0)*100:>10.0f}%{util:>9.2f}")
        rows.append([pop, it.get("p99_ms"), it.get("compliance"),
                     ba.get("p99_ms"), ba.get("compliance"), util])
    _write_csv(f"results/simulation/sim_scale_{'qos' if qos else 'base'}.csv",
               ["agents", "int_p99", "int_compliance", "batch_p99", "batch_compliance", "pg_util"], rows)


def federation_sweep(api_agents=(0, 30, 60, 120, 240, 480), horizon_s: float = 30.0) -> None:
    """Two contended backends; watch the bottleneck MIGRATE as the workload mix shifts.

    A fixed db-heavy load (40 batch agents on postgres) plus a growing api-heavy tenant
    (`slow_api` on external_api). At low api load postgres is the binding backend; as the
    api tenant grows, the bottleneck crosses over to external_api. Uses total station delay
    (gate + pool queue) as the signal — utilization pegs at 1.0 on both and can't
    distinguish them. This is the multi-backend analogue of the contention-migration knee
    (CN3): the dominant waiting term moves between stations as offered load changes.
    """
    print("\n=== federation sweep — bottleneck migration across two backends ===")
    print(f"{'api tenant':>11}{'pg wait':>10}{'api wait':>10}{'bottleneck':>13}")
    rows = []
    backends = [
        BackendSpec("postgres", pool_size=8, service_ms=20.0, service_cv=0.4),
        BackendSpec("external_api", pool_size=8, service_ms=80.0, service_cv=0.25),
    ]
    for na in api_agents:
        tiers = [
            TierSpec("batch", 40, think_ms=5, weight=WEIGHTS["batch"],
                     mix={"postgres": 1.0}, slo_ms=SLO["batch"]),          # fixed db load
            TierSpec("background", max(1, na), think_ms=5, weight=WEIGHTS["background"],
                     mix={"external_api": 1.0}, slo_ms=SLO["background"]),  # growing api load
        ]
        cfg = SimConfig(backends=backends, tiers=tiers, qos_enabled=True,
                        caps={"postgres": 8, "external_api": 8},
                        horizon_s=horizon_s, warmup_s=8.0, seed=2)
        s = summarize(run_sim(cfg), cfg)
        pg = s["per_backend"].get("postgres", {}).get("mean_wait_ms", 0)
        api = s["per_backend"].get("external_api", {}).get("mean_wait_ms", 0)
        bottleneck = "postgres" if pg >= api else "external_api"
        print(f"{na:>11}{pg:>8.0f}ms{api:>8.0f}ms{bottleneck:>13}")
        rows.append([na, pg, api, bottleneck])
    _write_csv("results/simulation/sim_federation.csv",
               ["api_tenant_agents", "pg_wait_ms", "api_wait_ms", "bottleneck"], rows)


def isolation_sweep(neighbour_sizes=(0, 100, 250, 500, 1000), horizon_s: float = 30.0) -> None:
    """A noisy-neighbour tenant floods postgres; does per-backend admission protect the
    interactive tier of the well-behaved tenant?"""
    print("\n=== isolation sweep — noisy neighbour vs per-backend admission ===")
    print(f"{'neighbour':>10}{'victim int p99':>16}{'victim int SLO':>16}")
    rows = []
    backends = [
        BackendSpec("postgres", pool_size=16, service_ms=20.0, service_cv=0.4),
        BackendSpec("fs", pool_size=256, service_ms=4.0, service_cv=0.2),
    ]
    for nb in neighbour_sizes:
        tiers = [
            TierSpec("interactive", 20, think_ms=500, weight=WEIGHTS["interactive"],
                     mix={"fs": 0.4, "postgres": 0.6}, slo_ms=SLO["interactive"]),  # victim
            TierSpec("background", nb, think_ms=2, weight=WEIGHTS["background"],
                     mix={"postgres": 1.0}, slo_ms=SLO["background"]),               # neighbour
        ]
        cfg = SimConfig(backends=backends, tiers=tiers, qos_enabled=True,
                        caps={"postgres": 16}, horizon_s=horizon_s, warmup_s=8.0, seed=3)
        s = summarize(run_sim(cfg), cfg)
        it = s["per_tier"].get("interactive", {})
        print(f"{nb:>10}{it.get('p99_ms',0):>14.0f}ms{it.get('compliance',0)*100:>15.0f}%")
        rows.append([nb, it.get("p99_ms"), it.get("compliance")])
    _write_csv("results/simulation/sim_isolation.csv", ["neighbour_agents", "victim_int_p99", "victim_int_compliance"], rows)


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("scale", "all"):
        scale_sweep(qos=False)
        scale_sweep(qos=True)
    if which in ("federation", "all"):
        federation_sweep()
    if which in ("isolation", "all"):
        isolation_sweep()


if __name__ == "__main__":
    main()
