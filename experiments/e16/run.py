"""
E16 harness (docs/21, frozen): plan, calibrate, run, sweep, manifest.

    python -m experiments.e16.run plan --stage pilot --out results/e16/plan_pilot.json
    python -m experiments.e16.run calibrate
    python -m experiments.e16.run run --plan results/e16/plan_pilot.json
    python -m experiments.e16.run sweep --capacities 6,13
    python -m experiments.e16.run manifest

Design points that matter for the pre-registration:
  * Resumable. A run is complete iff ``runs/<run_id>/COMPLETE`` exists. ``run`` skips complete
    runs, retries a failed run once with the same seed (docs/21 §9) and keeps every attempt's files.
  * Raw data only. Each attempt stores per-request rows, the controller log, a 1 Hz state sample and
    a metadata file; metrics are computed later from these files by a separate analysis script.
  * Output goes under ``results/e16/`` (or ``--out-root`` for smoke tests). E15 files are never
    touched, and QPC v1 / the Gradient limiter are launched exactly as they are.
  * B3 (Gradient limiter) is included. Its external_api cap used to be pinned at 8 by a duplicate
    dict key; docs/21 Amendment 2 (A1) fixes that without changing its algorithm. ``--exclude-b3``
    drops it from a plan.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import multiprocessing as mp
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

PROXY_PORT, SERVER_PORT, API_PORT = 8010, 8001, 8002
BUDGET = 32
SLO_MS = 300.0
LANE_FRACTION = 0.25
WEIGHTS = {"interactive": 8, "batch": 5, "background": 1}
WORKLOAD = {"interactive": 6, "batch": 44, "background": 6, "think_int_ms": 120.0}
CAPACITIES = [3, 5, 6, 7, 10, 13]
STATIC_DURATION, SHIFT_DURATION, SHIFT_AT = 90.0, 150.0, 75.0
STEADY_STATIC, STEADY_SHIFT = 60.0, 120.0
SHIFTS = [(10, 4), (4, 10)]
ROOT = Path("results/e16")

# variant -> how it is controlled. ctrl: module + optional --variant; static: cap rule.
VARIANTS: dict[str, dict] = {
    "V0":   {"ctrl": ("control.qpc_controller", None), "lane": 0.0},
    "V1":   {"ctrl": ("control.qpc_variants", "v1"), "lane": 0.0},
    "V2D":  {"ctrl": ("control.qpc_variants", "v2d"), "lane": 0.0},
    "V2A":  {"ctrl": ("control.qpc_variants", "v2a"), "lane": 0.0},
    "V2DL": {"ctrl": ("control.qpc_variants", "v2d"), "lane": LANE_FRACTION},
    "V2AL": {"ctrl": ("control.qpc_variants", "v2a"), "lane": LANE_FRACTION},
    "B1":   {"static": "oracle", "lane": 0.0},
    "B2":   {"static": 8, "lane": 0.0},
    "B3":   {"ctrl": ("experiments.adaptive_limiter", None), "lane": 0.0},
    "B4":   {"ctrl": ("experiments.aimd_limiter", None), "lane": 0.0},
}
ADAPTIVE = ["V0", "V1", "V2D", "B3", "B4"]
REFERENCES = ["B1", "B2"]


# ── plan ────────────────────────────────────────────────────────────────────────────────

def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _entry(stage: str, variant: str, c0: int, c1: int | None, rep: int) -> dict:
    shift = c1 is not None
    cond = f"C{c0:02d}to{c1:02d}" if shift else f"C{c0:02d}"
    return {
        "run_id": f"{stage}_{variant}_{cond}_r{rep:02d}", "stage": stage, "variant": variant,
        "C0": c0, "C1": c1, "rep": rep, "seed": _seed(stage, c0, c1, rep),
        "duration_s": SHIFT_DURATION if shift else STATIC_DURATION,
        "shift_at_s": SHIFT_AT if shift else None,
        "steady_from_s": STEADY_SHIFT if shift else STEADY_STATIC,
        "lane_fraction": VARIANTS[variant]["lane"],
    }


def build_plan(stage: str, n: int, n_ref: int, seed: int, include_b3: bool) -> list[dict]:
    adaptive = [v for v in ADAPTIVE if include_b3 or v != "B3"]
    cells: list[tuple[str, int, int | None, int]] = []     # variant, C0, C1, replications
    if stage == "s1":
        cells += [(v, c, None, n) for v in adaptive for c in CAPACITIES]
        cells += [(v, c, None, n_ref) for v in REFERENCES for c in CAPACITIES]
    elif stage == "s2":
        cells += [(v, c, None, n) for v in ("V2D", "V2A", "V2DL", "V2AL") for c in (6, 10)]
    elif stage == "s3":
        cells += [(v, a, b, n) for v in adaptive for a, b in SHIFTS]
        cells += [(v, a, b, n_ref) for v in REFERENCES for a, b in SHIFTS]
    elif stage == "pilot":
        cells += [(v, c, None, 3) for v in ("V1", "V2D") for c in (6, 13)]
    else:
        raise SystemExit(f"unknown stage {stage!r}")
    plan: list[dict] = []
    reps = max(r for *_, r in cells)
    for rep in range(reps):
        block = [_entry(stage, v, c0, c1, rep) for v, c0, c1, r in cells if rep < r]
        random.Random(seed * 1000 + rep).shuffle(block)
        plan.extend(block)
    return plan


def cmd_plan(a) -> None:
    runs = build_plan(a.stage, a.n, a.n_ref, a.seed, a.include_b3)
    doc = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "stage": a.stage, "n": a.n,
           "n_ref": a.n_ref, "seed": a.seed, "include_b3": a.include_b3,
           "git_commit": _git(), "runs": runs}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1))
    print(f"wrote {out}: {len(runs)} runs, "
          f"~{sum(r['duration_s'] + 15 for r in runs) / 3600:.1f} h of machine time")


# ── stack and load ───────────────────────────────────────────────────────────────────────

def _git() -> dict:
    def run(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10).stdout
        except Exception:  # noqa: BLE001
            return ""
    return {"commit": run("rev-parse", "HEAD").strip(), "dirty": bool(run("status", "--porcelain", "--", ".", ":(exclude)results").strip())}


class Stack:
    """Fresh stub + reference server + proxy for one run."""

    def __init__(self, c: int, lane: float, outdir: Path) -> None:
        self.c, self.lane, self.out, self.procs = c, lane, outdir, []

    def _spawn(self, name: str, args: list[str], env: dict) -> None:
        log = open(self.out / f"{name}.log", "w")
        e = {**os.environ, "PYTHONPATH": os.getcwd(), **env}
        self.procs.append(subprocess.Popen([sys.executable, "-m", *args], env=e,
                                           stdout=log, stderr=subprocess.STDOUT))

    def start(self) -> None:
        self._spawn("api", ["uvicorn", "backends.api_stub.server:app", "--host", "127.0.0.1",
                            "--port", str(API_PORT)],
                    {"API_CONCURRENCY": str(self.c), "API_QUEUE_MAX": "512"})
        self._spawn("server", ["uvicorn", "mcp_servers.reference_server:app", "--host", "127.0.0.1",
                               "--port", str(SERVER_PORT)],
                    {"API_STUB_URL": f"http://127.0.0.1:{API_PORT}/call"})
        self._spawn("proxy", ["uvicorn", "dataplane.proxy:app", "--host", "127.0.0.1",
                              "--port", str(PROXY_PORT)],
                    {"QOS_ENABLED": "1", "MCP_TRACE_PATH": str(self.out / "trace.jsonl"),
                     "QOS_LANE_FRACTION": str(self.lane)})
        urls = [f"http://127.0.0.1:{p}/healthz" for p in (API_PORT, SERVER_PORT, PROXY_PORT)]
        deadline = time.time() + 30
        with httpx.Client(timeout=2.0) as c:
            for u in urls:
                while True:
                    try:
                        if c.get(u).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    if time.time() > deadline:
                        raise RuntimeError(f"stack did not come up: {u}")
                    time.sleep(0.3)
            health = c.get(urls[0]).json()
        if int(health.get("concurrency", -1)) != self.c:
            raise RuntimeError(f"stub concurrency {health.get('concurrency')} != requested {self.c}")

    def stop(self) -> None:
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()
        self.procs = []
        time.sleep(0.5)


def _worker(agent_id, tier, think_ms, duration_s, target, q, barrier, started):
    rows = []
    try:
        async def run():
            headers = {"content-type": "application/json", "X-Agent-Tier": tier}
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0),
                                         limits=httpx.Limits(max_connections=4)) as c:
                try:
                    barrier.wait(timeout=60)
                except Exception:  # noqa: BLE001
                    pass
                started.set()
                t0 = time.perf_counter()
                k = 0
                while time.perf_counter() - t0 < duration_s:
                    body = {"jsonrpc": "2.0", "id": f"{tier[0]}{agent_id}-{k}", "method": "tools/call",
                            "params": {"name": "slow_api", "arguments": {"q": f"a{agent_id}"}}}
                    k += 1
                    t_abs, tc, ok = time.time(), time.perf_counter(), False
                    try:
                        r = await c.post(target, json=body, headers=headers)
                        ok = r.status_code == 200 and "error" not in r.json()
                    except Exception:  # noqa: BLE001
                        ok = False
                    rows.append((tier, round(t_abs, 3), round((time.perf_counter() - tc) * 1000, 3),
                                 int(ok)))
                    if think_ms:
                        await asyncio.sleep(think_ms / 1000.0)
        asyncio.run(run())
    finally:
        q.put(rows)


def _load_plan() -> list[tuple[str, int, float]]:
    w = WORKLOAD
    return ([("interactive", i, w["think_int_ms"]) for i in range(w["interactive"])]
            + [("batch", i, 0.0) for i in range(w["batch"])]
            + [("background", i, 0.0) for i in range(w["background"])])


# ── one run ──────────────────────────────────────────────────────────────────────────────

def _controller_cmd(variant: str, c0: int, outdir: Path) -> list[str] | None:
    spec = VARIANTS[variant]
    base = f"http://127.0.0.1:{PROXY_PORT}"
    if "static" in spec:
        return None
    module, vname = spec["ctrl"]
    if module in ("control.qpc_controller", "control.qpc_variants"):
        cmd = [sys.executable, "-m", module]
        if vname:
            cmd += ["--variant", vname]
        return cmd + ["--proxy", base, "--interval", "1.0", "--dwell", "3", "--budget-cap",
                      str(BUDGET), "--log", str(outdir / "controller.jsonl"), "--no-warm-start"]
    return [sys.executable, "-m", module, "--proxy", base, "--interval", "1.0",
            "--backend", "external_api", "--budget", str(BUDGET), "--log", str(outdir / "controller.jsonl")]


def _write_trace_summary(outdir: Path) -> None:
    """Keep a few bytes per tier from the (large, not versioned) proxy trace so the lane accounting in
    the analysis can be reproduced from the repository alone."""
    trace = outdir / "trace.jsonl"
    if not trace.exists():
        return
    n: dict[str, int] = {}
    busy: dict[str, float] = {}
    with open(trace) as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = r.get("tier", "?")
            n[t] = n.get(t, 0) + 1
            busy[t] = busy.get(t, 0.0) + float(r.get("exec_ms", 0.0))
    (outdir / "trace_summary.json").write_text(json.dumps({"n_by_tier": n, "exec_ms_by_tier": busy}))


def execute(entry: dict, outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{PROXY_PORT}"
    target = f"{base}/mcp"
    spec = VARIANTS[entry["variant"]]
    stack = Stack(entry["C0"], entry["lane_fraction"], outdir)
    samples: list[dict] = []
    stop_sampling = threading.Event()
    shift_info: dict = {}
    controller = None
    meta = {"entry": entry, "git": _git(), "python": sys.version.split()[0],
            "argv": sys.argv, "t_start": time.time(), "slo_ms": SLO_MS, "budget_cap": BUDGET,
            "workload": WORKLOAD, "weights": WEIGHTS}
    try:
        stack.start()
        os.environ["E16_SEED"] = str(entry["seed"] % 100000)
        static_cap = entry["C0"] if spec.get("static") == "oracle" else spec.get("static")
        with httpx.Client(timeout=httpx.Timeout(10.0)) as c:
            init_caps = {"external_api": static_cap if static_cap else BUDGET}
            c.post(f"{base}/control/config",
                   json={"qos_enabled": True, "weights": WEIGHTS, "caps": init_caps})
        cmd = _controller_cmd(entry["variant"], entry["C0"], outdir)
        if cmd:
            controller = subprocess.Popen(cmd, env={**os.environ, "PYTHONPATH": os.getcwd(),
                                                    "E16_PROBE_LOG": str(outdir / "probe_events.jsonl")},
                                          stdout=open(outdir / "controller.out", "w"),
                                          stderr=subprocess.STDOUT)

        def sample():
            with httpx.Client(timeout=httpx.Timeout(3.0)) as sc:
                while not stop_sampling.is_set():
                    try:
                        st = sc.get(f"{base}/control/state", params={"window_s": 2.0}).json()
                        samples.append({"t": time.time(),
                                        "backend": (st.get("per_backend") or {}).get("external_api"),
                                        "gate": ((st.get("config") or {}).get("gates") or {}).get("external_api")})
                    except Exception:  # noqa: BLE001
                        pass
                    stop_sampling.wait(1.0)

        threading.Thread(target=sample, daemon=True).start()

        plan = _load_plan()
        ctx = mp.get_context("spawn")
        q, barrier, started = ctx.Queue(), ctx.Barrier(len(plan)), ctx.Event()
        procs = [ctx.Process(target=_worker, daemon=True,
                             args=(aid, tier, think, entry["duration_s"], target, q, barrier, started))
                 for tier, aid, think in plan]
        for p in procs:
            p.start()
        if not started.wait(timeout=90):
            raise RuntimeError("load generators did not start")
        meta["t_load_start"] = time.time()

        if entry["C1"] is not None:
            def do_shift():
                time.sleep(entry["shift_at_s"])
                with httpx.Client(timeout=5.0) as sc:
                    sc.post(f"http://127.0.0.1:{API_PORT}/admin/concurrency", json={"value": entry["C1"]})
                shift_info["t_wall"] = time.time()
            threading.Thread(target=do_shift, daemon=True).start()

        rows: list[tuple] = []
        for _ in plan:
            rows.extend(q.get(timeout=entry["duration_s"] + 120))
        for p in procs:
            p.join(timeout=10)
        meta["t_load_end"] = time.time()
        meta["shift"] = shift_info or None
        with open(outdir / "rows.csv", "w") as fh:
            fh.write("tier,t_abs,latency_ms,ok\n")
            for r in rows:
                fh.write(",".join(map(str, r)) + "\n")
        meta["n_rows"] = len(rows)
        meta["status"] = "ok"
    except Exception as e:  # noqa: BLE001
        meta["status"] = "failed"
        meta["error"] = f"{type(e).__name__}: {e}"
    finally:
        stop_sampling.set()
        if controller is not None:
            controller.terminate()
            try:
                controller.wait(timeout=10)
            except subprocess.TimeoutExpired:
                controller.kill()
        with open(outdir / "state.jsonl", "w") as fh:
            for s in samples:
                fh.write(json.dumps(s) + "\n")
        stack.stop()
        _write_trace_summary(outdir)
        meta["t_end"] = time.time()
        (outdir / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def cmd_run(a) -> None:
    plan = json.loads(Path(a.plan).read_text())
    root = Path(a.out_root)
    todo = [r for r in plan["runs"] if not (root / "runs" / r["run_id"] / "COMPLETE").exists()]
    n_complete = len(plan["runs"]) - len(todo)
    if a.only_variant:
        todo = [r for r in todo if r["variant"] in a.only_variant.split(",")]
    if a.max_runs:
        todo = todo[: a.max_runs]
    print(f"{n_complete} of {len(plan['runs'])} planned runs complete, {len(todo)} selected to run")
    for i, entry in enumerate(todo, 1):
        if a.duration_override:                     # smoke tests only; never for counted runs
            entry = {**entry, "duration_s": a.duration_override,
                     "steady_from_s": a.duration_override * 2 / 3,
                     "shift_at_s": a.duration_override / 2 if entry["C1"] else None}
        base = root / "runs" / entry["run_id"]
        for attempt in (1, 2):
            t0 = time.time()
            meta = execute(entry, base / f"attempt{attempt}")
            print(f"[{i}/{len(todo)}] {entry['run_id']} attempt {attempt}: {meta['status']} "
                  f"({time.time() - t0:.0f}s)" + (f"  {meta.get('error')}" if meta["status"] != "ok" else ""))
            if meta["status"] == "ok":
                (base / "COMPLETE").write_text(f"attempt{attempt}\n")
                break


# ── calibration, ground-truth sweep, manifest ────────────────────────────────────────────

def saturation_from_state(state: list[dict], t0: float, duration: float,
                          n_rows: int | None = None, c: int | None = None) -> dict:
    """docs/21 §4.3 criterion: internal queue wait >= 0.5 x service time, at cap 32.

    Service time is the *run-wide floor* of the per-call server time (the lowest value seen anywhere in
    the run, the same idea as the estimator's service floor). Under heavy saturation every call in a
    telemetry window has queued, so a *window* minimum is itself queue-inflated and would understate the
    ratio; the first calibration pass used the window minimum and wrongly reported five capacities as
    unsaturated (see docs/21c). Wait is the mean server time over the second half of the run minus
    that floor.
    """
    pts = [(x["t"] - t0, x["backend"]) for x in state
           if x.get("backend") and x["backend"].get("mean_server_ms") and x["backend"].get("min_server_ms")]
    out: dict = {"method": "run_wide_floor", "saturated": False, "ratio": None}
    if not pts:
        return out
    floor = min(b["min_server_ms"] for _t, b in pts)
    tail = [b["mean_server_ms"] for t, b in pts if t >= duration / 2]
    if not tail:
        return out
    wait = sum(tail) / len(tail) - floor
    out.update(internal_wait_ms=round(wait, 1), service_ms=round(floor, 1),
               ratio=round(wait / floor, 2), saturated=bool(wait >= 0.5 * floor))
    if n_rows and c:
        out["throughput_per_slot_rps"] = round(n_rows / duration / c, 2)
    return out


def cmd_calibrate(a) -> None:
    """docs/21 §4.3. With ``--recompute`` the verdicts are recomputed from the saved raw state files
    (no stack is started); a pre-existing summary from the defective first pass is kept, renamed."""
    results = {}
    root = Path(a.out_root) / "calibration"
    for c in [int(x) for x in a.capacities.split(",")]:
        d = root / f"C{c:02d}"
        if a.recompute:
            meta = json.loads((d / "meta.json").read_text())
        else:
            entry = {**_entry("cal", "B2", c, None, 0), "duration_s": a.duration, "run_id": f"cal_C{c:02d}"}
            VARIANTS["B2"]["static"] = BUDGET            # cap 32, no controller
            try:
                meta = execute(entry, d)
            finally:
                VARIANTS["B2"]["static"] = 8
        s = [json.loads(line) for line in (d / "state.jsonl").read_text().splitlines()]
        res = saturation_from_state(s, meta.get("t_load_start", 0), a.duration, meta.get("n_rows"), c)
        res["status"] = meta["status"]
        results[c] = res
        print(f"C={c:2d}: wait {res.get('internal_wait_ms')} ms, service floor {res.get('service_ms')} ms, ratio "
              f"{res['ratio']}, throughput/slot {res.get('throughput_per_slot_rps')} rps -> "
              f"{'OK' if res['saturated'] else 'NOT SATURATED'}")
    target = root / "calibration.json"
    if target.exists():
        old = json.loads(target.read_text())
        if old and "method" not in next(iter(old.values())):
            keep = root / "calibration_firstpass_defective.json"
            if not keep.exists():
                target.rename(keep)
    target.write_text(json.dumps(results, indent=1))


def cmd_sweep(a) -> None:
    """Independent ground-truth knee per C (never writes E15 files)."""
    from experiments.e12_blind_id import _knee
    from experiments.e15_api_blind import _sweep
    root = Path(a.out_root) / "sweep"
    root.mkdir(parents=True, exist_ok=True)
    for c in [int(x) for x in a.capacities.split(",")]:
        out = root / f"C{c:02d}"
        out.mkdir(parents=True, exist_ok=True)
        stack = Stack(c, 0.0, out)
        try:
            stack.start()
            caps = sorted(set(list(range(1, c + 4)) + [c + 6, 20]))
            rows = asyncio.run(_sweep(f"http://127.0.0.1:{PROXY_PORT}/mcp", caps, 40, 4.0, 3.0, 3))
        finally:
            stack.stop()
        knee = _knee(rows)
        (out / "sweep.json").write_text(json.dumps({"C": c, "swept_knee": knee, "rows": rows}, indent=1))
        print(f"C={c}: swept knee {knee} ({'agrees' if knee is not None and abs(knee - c) <= 1 else 'DISAGREES'})")


def cmd_manifest(a) -> None:
    root = Path(a.out_root)
    lines = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.sha256":
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.as_posix()}")
    (root / "MANIFEST.sha256").write_text("\n".join(lines) + "\n")
    print(f"wrote {root / 'MANIFEST.sha256'} ({len(lines)} files)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--stage", required=True, choices=["s1", "s2", "s3", "pilot"])
    p.add_argument("--n", type=int, default=12)
    p.add_argument("--n-ref", type=int, default=5)
    p.add_argument("--seed", type=int, default=16)
    p.add_argument("--exclude-b3", dest="include_b3", action="store_false")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("run")
    p.add_argument("--plan", required=True)
    p.add_argument("--out-root", default=str(ROOT))
    p.add_argument("--only-variant")
    p.add_argument("--max-runs", type=int)
    p.add_argument("--duration-override", type=float, help="smoke tests only")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("calibrate")
    p.add_argument("--capacities", default=",".join(map(str, CAPACITIES)))
    p.add_argument("--duration", type=float, default=45.0)
    p.add_argument("--recompute", action="store_true",
                   help="recompute verdicts from the saved raw state files; start no stack")
    p.add_argument("--out-root", default=str(ROOT))
    p.set_defaults(fn=cmd_calibrate)
    p = sub.add_parser("sweep")
    p.add_argument("--capacities", default=",".join(map(str, CAPACITIES)))
    p.add_argument("--out-root", default=str(ROOT))
    p.set_defaults(fn=cmd_sweep)
    p = sub.add_parser("manifest")
    p.add_argument("--out-root", default=str(ROOT))
    p.set_defaults(fn=cmd_manifest)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
