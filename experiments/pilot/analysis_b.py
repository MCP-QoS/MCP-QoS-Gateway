"""Pre-registered Stage B analysis: GO-2 (synchronization) and GO-3 (utility). docs/17 §6, with
the precise definitions of §10 amendment 3. Written and committed before any Stage B data exists.

GO-2  x_{i,t} = 1 iff agent i chose the PRIMARY-backed tool in round t (wait = 0; invalid
      excluded). p̂_t = mean over valid agents. Per rep r:
          V_r = Var_t(p̂_{r,t}) (ddof=1),   D_r = mean_t[ p̂_{r,t}(1-p̂_{r,t}) / (N_{r,t}-1) ]
      Per condition (3 reps pooled): H = mean_r V_r / mean_r D_r.
      Null calibration: permute each agent's x across rounds within each rep (200 permutations);
      the mean permuted H must lie in [0.8, 1.2], otherwise GO-2 is not evaluated.
      CI: moving-block bootstrap over rounds (block 5) within each rep, 10,000 resamples;
      GO-2 passes iff H_B2 - H_B1 > 0 with the 95% CI excluding 0.
GO-3  Per agent-round utility u = 1 iff the round produced a correct answer whose work unit
      finished within the 2 s deadline (else 0, including waits). U = mean u.
      Infrastructure: lookup-call p99 (all agent calls) and interactive SLO compliance (share of
      agent calls <= 150 ms). GO-3 passes iff (p99_B1 - p99_B2 > 0 OR compliance_B2 -
      compliance_B1 > 0, CI excluding 0) AND the 95% lower bound of U_B2 / U_B1 >= 0.95.
      Same block bootstrap.

    python -m experiments.pilot.analysis_b   # -> results/pilot/stage_b_analysis.{json,md}
"""
from __future__ import annotations

import json
import os
from collections import defaultdict

import numpy as np

from experiments.pilot import config
from experiments.pilot.stack import ROOT

OUT = os.path.join(ROOT, "results", "pilot")
N_BOOT = 10_000
N_PERM = 200
BLOCK = 5
SEED = 20261007
NULL_BAND = (0.8, 1.2)
U_RATIO_FLOOR = 0.95


def load() -> list[dict]:
    with open(os.path.join(OUT, "stage_b_decisions.jsonl")) as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ── data shaping ──────────────────────────────────────────────────────────────

def reps_matrix(rows: list[dict], condition: str) -> list[np.ndarray]:
    """One (rounds x agents) array per rep: 1 primary, 0 other/wait, nan invalid."""
    out = []
    for rep in sorted({r["rep"] for r in rows if r["condition"] == condition}):
        rs = [r for r in rows if r["rep"] == rep]
        rounds = sorted({r["round"] for r in rs})
        agents = sorted({r["agent"] for r in rs})
        m = np.full((len(rounds), len(agents)), np.nan)
        ri, ai = {t: i for i, t in enumerate(rounds)}, {a: j for j, a in enumerate(agents)}
        for r in rs:
            if r["chose_primary"] is not None:
                m[ri[r["round"]], ai[r["agent"]]] = float(r["chose_primary"])
        out.append(m)
    return out


def _vd(m: np.ndarray) -> tuple[float, float]:
    n = np.sum(~np.isnan(m), axis=1)
    p = np.nanmean(m, axis=1)
    ok = n > 1
    return float(np.var(p[ok], ddof=1)), float(np.mean(p[ok] * (1 - p[ok]) / (n[ok] - 1)))


def sync_index(reps: list[np.ndarray]) -> float:
    vs, ds = zip(*[_vd(m) for m in reps])
    return float(np.mean(vs) / np.mean(ds)) if np.mean(ds) > 0 else float("nan")


def permuted_null(reps: list[np.ndarray], n_perm: int = N_PERM, seed: int = SEED) -> float:
    rng = np.random.default_rng(seed)
    hs = []
    for _ in range(n_perm):
        perm = []
        for m in reps:
            q = m.copy()
            for j in range(q.shape[1]):
                q[:, j] = q[rng.permutation(q.shape[0]), j]
            perm.append(q)
        hs.append(sync_index(perm))
    return float(np.nanmean(hs))


def _block_index(n: int, rng) -> np.ndarray:
    """Moving-block bootstrap row index of length n (blocks of BLOCK consecutive rounds)."""
    starts = rng.integers(0, max(1, n - BLOCK + 1), size=int(np.ceil(n / BLOCK)))
    return np.concatenate([np.arange(s, min(s + BLOCK, n)) for s in starts])[:n]


# ── GO-2 ──────────────────────────────────────────────────────────────────────

def go2(rows: list[dict]) -> dict:
    has_b3 = any(r.get("condition") == "B3" for r in rows)
    b1, b2 = reps_matrix(rows, "B1"), reps_matrix(rows, "B2")
    h1, h2 = sync_index(b1), sync_index(b2)
    null = {"B1": permuted_null(b1), "B2": permuted_null(b2)}
    if has_b3:
        b3 = reps_matrix(rows, "B3")
        h3 = sync_index(b3)
        null["B3"] = permuted_null(b3)
    valid = all(NULL_BAND[0] <= v <= NULL_BAND[1] for v in null.values())
    rng = np.random.default_rng(SEED)
    diffs = np.empty(N_BOOT)
    diffs_b3 = np.empty(N_BOOT) if has_b3 else None
    for i in range(N_BOOT):
        r1 = [m[_block_index(m.shape[0], rng)] for m in b1]
        r2 = [m[_block_index(m.shape[0], rng)] for m in b2]
        diffs[i] = sync_index(r2) - sync_index(r1)
        if has_b3:
            r3 = [m[_block_index(m.shape[0], rng)] for m in b3]
            diffs_b3[i] = sync_index(r2) - sync_index(r3)
    lo, hi = np.nanpercentile(diffs, [2.5, 97.5])
    res = {"pass": bool(valid and lo > 0), "evaluated": valid,
           "H_B1": h1, "H_B2": h2, "diff": h2 - h1, "ci95": [float(lo), float(hi)],
           "H_per_rep": {"B1": [sync_index([m]) for m in b1], "B2": [sync_index([m]) for m in b2]},
           "null_permuted_H": null, "null_band": list(NULL_BAND)}
    if has_b3:
        lo3, hi3 = np.nanpercentile(diffs_b3, [2.5, 97.5])
        res.update({
            "H_B3": h3,
            "diff_b2_minus_b3": h2 - h3,
            "b3_desync_ci95": [float(lo3), float(hi3)],
            "b3_desync_pass": bool(lo3 > 0),
        })
        res["H_per_rep"]["B3"] = [sync_index([m]) for m in b3]
    return res


# ── GO-3 ──────────────────────────────────────────────────────────────────────

def _cond_series(rows, condition):
    """Per rep: list over rounds of (sum of utilities, valid agents, agent call latencies)."""
    out = []
    for rep in sorted({r["rep"] for r in rows if r["condition"] == condition}):
        acc = defaultdict(lambda: [0.0, 0, []])
        for r in rows:
            if r["rep"] != rep:
                continue
            a = acc[r["round"]]
            if r["action"] != "invalid":
                a[0] += 1.0 if (r.get("correct") and r.get("on_time")) else 0.0
                a[1] += 1
            a[2].extend(r.get("call_ms") or [])
        out.append([(a[0], a[1], np.asarray(a[2], dtype=float))
                    for _, a in sorted(acc.items())])
    return out


def _metrics(series) -> tuple[float, float, float]:
    su = sum(x[0] for rep in series for x in rep)
    nu = sum(x[1] for rep in series for x in rep)
    parts = [x[2] for rep in series for x in rep if x[2].size]
    calls = np.concatenate(parts) if parts else np.array([])
    p99 = float(np.percentile(calls, 99)) if calls.size else float("nan")
    comp = float(np.mean(calls <= config.INTERACTIVE_CALL_SLO_MS)) if calls.size else float("nan")
    return (su / nu if nu else float("nan")), p99, comp


def go3(rows: list[dict]) -> dict:
    has_b3 = any(r.get("condition") == "B3" for r in rows)
    s1, s2 = _cond_series(rows, "B1"), _cond_series(rows, "B2")
    (u1, p1, c1), (u2, p2, c2) = _metrics(s1), _metrics(s2)
    s3 = _cond_series(rows, "B3") if has_b3 else None
    u3, p3, c3 = _metrics(s3) if has_b3 else (None, None, None)

    rng = np.random.default_rng(SEED + 1)
    ratio, dp99, dcomp = (np.empty(N_BOOT) for _ in range(3))
    ratio_b3, dp99_b3, dcomp_b3 = (np.empty(N_BOOT) for _ in range(3)) if has_b3 else (None, None, None)

    for i in range(N_BOOT):
        r1 = [[rep[j] for j in _block_index(len(rep), rng)] for rep in s1]
        r2 = [[rep[j] for j in _block_index(len(rep), rng)] for rep in s2]
        (bu1, bp1, bc1), (bu2, bp2, bc2) = _metrics(r1), _metrics(r2)
        ratio[i] = bu2 / bu1 if bu1 > 0 else np.nan
        dp99[i], dcomp[i] = bp1 - bp2, bc2 - bc1
        if has_b3:
            r3 = [[rep[j] for j in _block_index(len(rep), rng)] for rep in s3]
            (bu3, bp3, bc3) = _metrics(r3)
            ratio_b3[i] = bu3 / bu1 if bu1 > 0 else np.nan
            dp99_b3[i], dcomp_b3[i] = bp1 - bp3, bc3 - bc1

    ci = lambda x: [float(v) for v in np.nanpercentile(x, [2.5, 97.5])]  # noqa: E731
    r_ci, p_ci, c_ci = ci(ratio), ci(dp99), ci(dcomp)
    infra = p_ci[0] > 0 or c_ci[0] > 0
    res = {"pass": bool(infra and r_ci[0] >= U_RATIO_FLOOR),
           "U": {"B1": u1, "B2": u2, "ratio": u2 / u1 if u1 else float("nan"), "ratio_ci95": r_ci},
           "p99_ms": {"B1": p1, "B2": p2, "improvement_ci95": p_ci},
           "slo_compliance": {"B1": c1, "B2": c2, "improvement_ci95": c_ci},
           "infra_improved": bool(infra), "u_ratio_floor": U_RATIO_FLOOR}
    if has_b3:
        r3_ci, p3_ci, c3_ci = ci(ratio_b3), ci(dp99_b3), ci(dcomp_b3)
        infra_b3 = p3_ci[0] > 0 or c3_ci[0] > 0
        res["U"]["B3"] = u3
        res["U"]["ratio_B3_B1"] = u3 / u1 if u1 else float("nan")
        res["U"]["ratio_B3_B1_ci95"] = r3_ci
        res["p99_ms"]["B3"] = p3
        res["p99_ms"]["b3_improvement_ci95"] = p3_ci
        res["slo_compliance"]["B3"] = c3
        res["slo_compliance"]["b3_improvement_ci95"] = c3_ci
        res["b3_pass"] = bool(infra_b3 and r3_ci[0] >= U_RATIO_FLOOR)
    return res


# ── reported, not gating ──────────────────────────────────────────────────────

def descriptives(rows: list[dict]) -> dict:
    out = {}
    conds = ("B1", "B2", "B3") if any(r.get("condition") == "B3" for r in rows) else ("B1", "B2")
    for c in conds:
        rs = [r for r in rows if r["condition"] == c]
        n = len(rs) or 1
        tool = [r for r in rs if r.get("quality")]
        out[c] = {"decisions": len(rs),
                  "primary_rate": sum(r.get("chose_primary") is True for r in rs) / n,
                  "replica_rate": sum(r.get("quality") == "replica" for r in rs) / n,
                  "wait_rate": sum(r["action"] == "wait" for r in rs) / n,
                  "invalid_rate": sum(r["action"] == "invalid" for r in rs) / n,
                  "accuracy": (sum(bool(r.get("correct")) for r in tool) / len(tool)) if tool else None}
        p = [np.nanmean(m, axis=1) for m in reps_matrix(rows, c)]
        spec = []
        for series in p:
            x = series - np.mean(series)
            power = np.abs(np.fft.rfft(x)) ** 2
            if power.size > 1:
                k = int(np.argmax(power[1:]) + 1)
                spec.append({"period_rounds": round(len(x) / k, 2), "amplitude": float(np.std(series))})
        out[c]["load_share_spectrum"] = spec
    return out


def analyze(rows: list[dict]) -> dict:
    return {"go2": go2(rows), "go3": go3(rows), "descriptives": descriptives(rows),
            "bootstrap": {"resamples": N_BOOT, "block_rounds": BLOCK, "seed": SEED,
                          "null_permutations": N_PERM}}


def main() -> None:
    res = analyze(load())
    with open(os.path.join(OUT, "stage_b_analysis.json"), "w") as fh:
        json.dump(res, fh, indent=2)
    g2, g3 = res["go2"], res["go3"]
    md = ["# Stage B — pre-registered GO-2 / GO-3 analysis (docs/17 §6, amendment 3)", "",
          f"**GO-2: {'PASS' if g2['pass'] else ('FAIL' if g2['evaluated'] else 'NOT EVALUATED (null check failed)')}** "
          f"— H_B1 = {g2['H_B1']:.2f}, H_B2 = {g2['H_B2']:.2f}, diff {g2['diff']:+.2f}, "
          f"95% CI [{g2['ci95'][0]:+.2f}, {g2['ci95'][1]:+.2f}]; permuted null "
          f"B1 {g2['null_permuted_H']['B1']:.2f} / B2 {g2['null_permuted_H']['B2']:.2f}.", "",
          f"**GO-3: {'PASS' if g3['pass'] else 'FAIL'}** — U ratio B2/B1 = {g3['U']['ratio']:.3f} "
          f"(95% CI [{g3['U']['ratio_ci95'][0]:.3f}, {g3['U']['ratio_ci95'][1]:.3f}], floor 0.95); "
          f"p99 {g3['p99_ms']['B1']:.0f} → {g3['p99_ms']['B2']:.0f} ms; SLO compliance "
          f"{g3['slo_compliance']['B1']:.1%} → {g3['slo_compliance']['B2']:.1%}.", "",
          "```json", json.dumps(res["descriptives"], indent=2), "```"]
    with open(os.path.join(OUT, "stage_b_analysis.md"), "w") as fh:
        fh.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
