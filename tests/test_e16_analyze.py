"""E16 analysis tested against synthetic records with known answers (docs/21 §6-§9)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from experiments.e16 import analyze as an

T0 = 1000.0


def _meta(c0=6, c1=None, variant="V2D", stage="s1", rep=0, dur=90, steady=60, shift_wall=None, status="ok"):
    return {"entry": {"run_id": f"{stage}_{variant}_C{c0}_r{rep}", "stage": stage, "variant": variant,
                      "C0": c0, "C1": c1, "rep": rep, "duration_s": dur, "steady_from_s": steady},
            "t_load_start": T0, "status": status,
            "shift": {"t_wall": shift_wall} if shift_wall is not None else None}


def _rows(dur=90, bad_until=5.0, bad_from=None, bad_to=None):
    """Interactive calls every 0.1 s, batch calls every 0.05 s (rel. times)."""
    rows = []
    for i in range(int(dur * 10)):
        t = i * 0.1
        lat = 400.0 if (t < bad_until or (bad_from is not None and bad_from <= t < bad_to)) else 100.0
        rows.append({"tier": "interactive", "t": t, "lat": lat, "ok": True})
    for i in range(int(dur * 20)):
        rows.append({"tier": "batch", "t": i * 0.05, "lat": 100.0, "ok": True})
    return rows


def _state(caps_by_second):
    return [{"t": T0 + i, "backend": {}, "gate": {"capacity": c}} for i, c in enumerate(caps_by_second)]


# ── per-run metrics ───────────────────────────────────────────────────────────

class TestRunMetrics:
    def test_exact_identification(self):
        caps = [32] * 5 + [6] * 85
        m = an.compute_metrics(_meta(), _rows(), _state(caps), [{"event": "settle", "t": T0 + 5, "fallback": False}])
        assert (m["final_cap"], m["abs_err"], m["signed_err"]) == (6, 0, 0)
        assert not m["overshoot"] and not m["undershoot"]
        assert m["convergence_s"] == pytest.approx(5.0)
        assert m["id_viol_frac"] == pytest.approx(1.0)            # every call before 5 s breached the SLO
        assert m["id_window_calls"] == 50
        assert m["compliance_steady"] == pytest.approx(1.0)
        assert m["compliance_full"] == pytest.approx(850 / 900)
        assert m["p99_steady_ms"] == pytest.approx(100.0)
        assert m["tput_total_steady"] == pytest.approx(30.0)
        assert m["tput_inter_steady"] == pytest.approx(10.0)
        assert m["tput_nonint_steady"] == pytest.approx(20.0)
        assert m["tput_lost_probing"] == pytest.approx(0.0, abs=1e-9)
        assert m["fallback_used"] is False and m["n_settles"] == 1

    def test_overshoot_and_undershoot(self):
        over = an.compute_metrics(_meta(), _rows(), _state([32] * 5 + [8] * 85), [])
        under = an.compute_metrics(_meta(), _rows(), _state([32] * 5 + [4] * 85), [])
        assert (over["abs_err"], over["signed_err"], over["overshoot"]) == (2, 2, True)
        assert (under["abs_err"], under["signed_err"], under["undershoot"]) == (2, -2, True)

    def test_probing_seconds_count_samples_below_final(self):
        caps = [2] * 4 + [6] * 86                       # probes up from 2 to 6
        m = an.compute_metrics(_meta(), _rows(), _state(caps), [])
        assert m["probing_seconds"] == 4.0
        assert m["convergence_s"] == pytest.approx(4.0)

    def test_oscillation_counts_direction_reversals(self):
        caps = [6, 7, 6, 7, 6] + [6] * 85
        m = an.compute_metrics(_meta(), _rows(), _state(caps), [])
        assert m["reversals"] == 3

    def test_fallback_flag_from_events(self):
        m = an.compute_metrics(_meta(), _rows(), _state([6] * 90),
                               [{"event": "settle", "t": T0 + 3, "fallback": True}])
        assert m["fallback_used"] is True

    def test_empty_state_is_malformed(self):
        assert "malformed" in an.compute_metrics(_meta(), _rows(), [], [])

    def test_shift_recovery_and_detection(self):
        caps = [10] * 82 + [4] * 68
        meta = _meta(c0=10, c1=4, dur=150, steady=120, shift_wall=T0 + 75)
        rows = _rows(dur=150, bad_until=0.0, bad_from=75.0, bad_to=90.0)
        ev = [{"event": "shift_detected", "t": T0 + 80, "variant": "V2D", "cap": 10}]
        m = an.compute_metrics(meta, rows, _state(caps), ev)
        assert m["C_end"] == 4 and m["final_cap"] == 4 and m["abs_err"] == 0
        assert m["detection_delay_s"] == pytest.approx(5.0)
        assert m["recovery_s"] == pytest.approx(15.0)   # cap right by 82 s, SLO met again from 90 s

    def test_shift_not_recovered(self):
        meta = _meta(c0=10, c1=4, dur=150, steady=120, shift_wall=T0 + 75)
        m = an.compute_metrics(meta, _rows(dur=150, bad_until=0.0), _state([10] * 150), [])
        assert m["detection_delay_s"] is None
        assert m["recovery_s"] is None
        assert m["abs_err"] == 6


# ── statistics ────────────────────────────────────────────────────────────────

class TestStatistics:
    def test_t_ci_known_values(self):
        ci = an.t_ci([1.0, 2.0, 3.0, 4.0, 5.0])
        assert ci["mean"] == 3.0 and ci["n"] == 5
        assert ci["lo"] == pytest.approx(3.0 - 2.7764451 * (1.5811388 / 5 ** 0.5), rel=1e-5)

    def test_t_ci_degenerate(self):
        assert an.t_ci([])["mean"] is None
        assert an.t_ci([2.0])["lo"] is None
        assert an.t_ci([None, 1.0, 3.0])["n"] == 2

    def test_permutation_exact(self):
        assert an.perm_p([1.0] * 6) == pytest.approx(2 / 64)
        assert an.perm_p([1.0, -1.0, 1.0, -1.0]) == pytest.approx(1.0)
        assert an.perm_p([1.0]) is None

    def test_permutation_is_deterministic(self):
        d = [0.3 + 0.01 * i for i in range(20)]
        assert an.perm_p(d) == an.perm_p(d)

    def test_holm(self):
        out = an.holm({"a": 0.01, "b": 0.04})
        assert out["a"]["threshold"] == pytest.approx(0.025) and out["a"]["significant"]
        assert out["b"]["threshold"] == pytest.approx(0.05) and out["b"]["significant"]
        out = an.holm({"a": 0.03, "b": 0.04})
        assert not out["a"]["significant"] and not out["b"]["significant"]


# ── decision rules ────────────────────────────────────────────────────────────

def _m(stage, variant, c0, rep, **kw):
    base = {"stage": stage, "variant": variant, "C0": c0, "C1": None, "rep": rep, "overshoot": False,
            "undershoot": False}
    return {**base, **kw}


def _s1(v1_err=1.0, v2_tput=98.0):
    v0 = {3: 1, 5: 3, 6: 2, 7: 1, 10: 2, 13: 19}
    out = []
    for rep in range(8):
        wob = 0.02 * (rep - 3.5)
        for c in an.CAPS_ALL:
            out.append(_m("s1", "V0", c, rep, abs_err=float(v0[c]) + wob, tput_total_steady=95.0))
            out.append(_m("s1", "V1", c, rep, abs_err=v1_err + wob, tput_total_steady=97.0))
            out.append(_m("s1", "V2D", c, rep, abs_err=0.2 + abs(wob), tput_total_steady=v2_tput))
            out.append(_m("s1", "B1", c, rep, abs_err=0.0, tput_total_steady=100.0))
    return out


class TestDecisions:
    def test_h1_supported_when_v2_clearly_better(self):
        h = an.h1_report(_s1())
        assert h["criteria"] == {"1_vs_V0": True, "2_vs_V1": True,
                                 "3_no_cap_worse_than_V0_by_1": True, "4_throughput_within_5pct_of_B1": True}
        assert h["H1_supported"] and not h["H3_reject_V2"]
        assert h["strata"]["excl_13"]["vs_V0"]["relative_reduction"] > 0.8

    def test_h3_rejects_v2_when_bisection_is_as_good(self):
        h = an.h1_report(_s1(v1_err=0.22))
        assert h["criteria"]["2_vs_V1"] is False
        assert h["H3_reject_V2"] and not h["H1_supported"]

    def test_h1_fails_on_throughput(self):
        h = an.h1_report(_s1(v2_tput=90.0))
        assert h["criteria"]["4_throughput_within_5pct_of_B1"] is False
        assert not h["H1_supported"] and h["H3_reject_V2"]

    def test_c13_does_not_decide_the_five_capacity_criteria(self):
        rows = [m for m in _s1()]
        for m in rows:
            if m["C0"] == 13 and m["variant"] == "V0":
                m["abs_err"] = 0.2                         # V0 no longer pathological at C = 13
        h = an.h1_report(rows)
        assert h["strata"]["excl_13"]["vs_V0"]["relative_reduction"] > 0.8     # unchanged

    def test_incomplete_replicates_are_dropped(self):
        rows = [m for m in _s1() if not (m["variant"] == "V1" and m["rep"] == 7)]
        h = an.h1_report(rows)
        assert h["strata"]["excl_13"]["vs_V1"]["n_replicates"] == 7

    def test_h2_factorial(self):
        viol = {"V2D": 0.40, "V2A": 0.10, "V2DL": 0.15, "V2AL": 0.04}
        tp = {"V2D": 100.0, "V2A": 98.0, "V2DL": 95.0, "V2AL": 93.0}
        rows = []
        for rep in range(6):
            wob = 0.002 * rep
            for c in (6, 10):
                for v in viol:
                    rows.append(_m("s2", v, c, rep, id_viol_frac=viol[v] + wob, tput_nonint_steady=tp[v]))
        h2 = an.h2_report(rows)["effects"]
        assert h2["ascending_vs_descending_nolane"]["supported"]
        assert h2["lane_vs_nolane_descending"]["relative_reduction"] == pytest.approx(0.625, abs=0.02)
        assert h2["lane_vs_nolane_descending"]["batch_background_cost"] == pytest.approx(0.05, abs=1e-6)

    def test_h2_rejected_when_the_lane_costs_too_much(self):
        rows = []
        for rep in range(6):
            for c in (6, 10):
                for v, vf, tp in (("V2D", 0.4, 100.0), ("V2A", 0.4, 100.0), ("V2DL", 0.1, 80.0), ("V2AL", 0.1, 80.0)):
                    rows.append(_m("s2", v, c, rep, id_viol_frac=vf + 0.001 * rep, tput_nonint_steady=tp))
        eff = an.h2_report(rows)["effects"]["lane_vs_nolane_descending"]
        assert eff["relative_reduction"] > 0.5 and eff["batch_background_cost"] == pytest.approx(0.2)
        assert eff["supported"] is False


# ── loading, exclusions, reproducibility ──────────────────────────────────────

def _write_run(root: Path, name: str, *, complete=True, status="ok", rows_text=None, c0=6):
    d = root / "runs" / name / "attempt1"
    d.mkdir(parents=True)
    meta = _meta(c0=c0, status=status)
    meta["entry"]["run_id"] = name
    (d / "meta.json").write_text(json.dumps(meta))
    rows = rows_text if rows_text is not None else "tier,t_abs,latency_ms,ok\n" + "\n".join(
        f"interactive,{T0 + i * 0.1},100.0,1" for i in range(900))
    (d / "rows.csv").write_text(rows)
    (d / "state.jsonl").write_text("\n".join(json.dumps(s) for s in _state([6] * 90)))
    if complete:
        (root / "runs" / name / "COMPLETE").write_text("attempt1\n")


class TestCollect:
    def test_valid_and_excluded_runs(self, tmp_path):
        _write_run(tmp_path, "s1_V2D_C06_r00")
        _write_run(tmp_path, "s1_V2D_C06_r01", complete=False)
        _write_run(tmp_path, "s1_V2D_C06_r02", status="failed")
        _write_run(tmp_path, "s1_V2D_C06_r03", rows_text="tier,t_abs\nbroken")
        metrics, excluded = an.collect(tmp_path)
        assert [m["run_id"] for m in metrics] == ["s1_V2D_C06_r00"]
        reasons = {e["run_id"]: e["reason"] for e in excluded}
        assert "COMPLETE" in reasons["s1_V2D_C06_r01"]
        assert reasons["s1_V2D_C06_r02"] == "status failed"
        assert "malformed" in reasons["s1_V2D_C06_r03"]

    def test_saturation_failure_excludes(self, tmp_path):
        _write_run(tmp_path, "s1_V2D_C13_r00", c0=13)
        metrics, excluded = an.collect(tmp_path, saturation={13: False})
        assert not metrics and "saturation" in excluded[0]["reason"]

    def test_report_is_reproducible(self, tmp_path):
        for r in range(3):
            _write_run(tmp_path, f"s1_V2D_C06_r0{r}")
        m1, e1 = an.collect(tmp_path)
        m2, e2 = an.collect(tmp_path)
        a = an.render(an.build_report(m1, e1))
        b = an.render(an.build_report(m2, e2))
        assert a == b
        assert json.dumps(an.build_report(m1, e1), sort_keys=True) == json.dumps(an.build_report(m2, e2), sort_keys=True)


# ── resource accounting for the lane comparison ───────────────────────────────

class TestResourceAccounting:
    def test_lane_reservation_matches_the_gate(self):
        from dataplane.scheduler import _LaneBackendGate
        for cap in range(1, 33):
            for frac in (0.0, 0.25, 0.5):
                gate = _LaneBackendGate(cap, frac) if frac else None
                expected = gate._reserved() if gate else 0
                assert an.lane_reserved(cap, frac) == expected

    def test_entitled_slots_with_and_without_lane(self):
        caps = [8] * 90
        plain = an.compute_metrics(_meta(c0=8), _rows(), _state(caps), [])
        meta = _meta(c0=8)
        meta["entry"]["lane_fraction"] = 0.25
        lane = an.compute_metrics(meta, _rows(), _state(caps), [])
        assert plain["entitled_interactive"] == 8 and plain["entitled_nonint"] == 8
        assert lane["entitled_interactive"] == 8 and lane["entitled_nonint"] == 6      # r = 2 of 8

    def test_inflight_from_trace_uses_littles_law(self):
        trace = ([{"tier": "interactive", "exec_ms": 100.0}] * 450 + [{"tier": "batch", "exec_ms": 100.0}] * 1800)
        m = an.compute_metrics(_meta(c0=8), _rows(), _state([8] * 90), [], trace)
        assert m["inflight_interactive_full"] == pytest.approx(450 * 0.1 / 90)         # 0.5
        assert m["inflight_batch_full"] == pytest.approx(2.0)
        assert m["inflight_total_full"] == pytest.approx(2.5)


# ── pilot: only variance and validity may be read from it ─────────────────────

class TestPilot:
    def _pilot(self, noisy=1.0):
        out = []
        for v, base in (("V1", 1.0), ("V2D", 0.2)):
            for c in (6, 13):
                for rep, w in enumerate((-1.0, 0.0, 1.0)):
                    out.append({"stage": "pilot", "variant": v, "C0": c, "C1": None, "rep": rep,
                                "abs_err": base + noisy * w, "fallback_used": False})
        return out

    def test_power_function_matches_the_registered_table(self):
        assert an.power_paired(8, 0.5, 1.0) == pytest.approx(0.41, abs=0.01)
        assert an.power_paired(12, 0.5, 1.0) == pytest.approx(0.66, abs=0.01)
        assert an.power_paired(5, 0.5, 0.5) == pytest.approx(0.66, abs=0.01)

    def test_n_rule_picks_the_smallest_adequate_n(self):
        assert an.choose_n(0.5)["n"] == 8 and not an.choose_n(0.5)["underpowered"]
        assert an.choose_n(0.8)["n"] in (12, 16)
        assert an.choose_n(5.0) == {"n": 16, "power": pytest.approx(an.power_paired(16, 0.5, 5.0)),
                                    "underpowered": True}

    def test_report_exposes_variance_not_effects(self):
        rep = an.pilot_report(self._pilot(), [])
        assert rep["valid_runs"] == 12 and rep["sigma_used"] > 1.0       # conservative upper bound
        assert set(rep) == {"valid_runs", "excluded", "fallback_rate_V2D", "sigma_per_variant",
                            "sigma_used", "n_rule"}
        dumped = json.dumps(rep)
        assert "mean" not in dumped and "relative_reduction" not in dumped

    def test_report_does_not_change_when_only_effects_change(self):
        a = an.pilot_report(self._pilot(), [])
        shifted = self._pilot()
        for m in shifted:
            if m["variant"] == "V2D":
                m["abs_err"] += 5.0                       # a huge "effect"; variance is untouched
        b = an.pilot_report(shifted, [])
        assert a["sigma_used"] == b["sigma_used"] and a["n_rule"] == b["n_rule"]


class TestTraceSummary:
    def test_summary_replaces_the_full_trace(self, tmp_path):
        from experiments.e16.run import _write_trace_summary
        d = tmp_path / "a"
        d.mkdir()
        (d / "trace.jsonl").write_text("\n".join(json.dumps(r) for r in (
            [{"tier": "interactive", "exec_ms": 100.0}] * 3 + [{"tier": "batch", "exec_ms": 50.0}] * 4)) + "\nnot json\n")
        _write_trace_summary(d)
        assert json.loads((d / "trace_summary.json").read_text()) == {
            "n_by_tier": {"interactive": 3, "batch": 4},
            "exec_ms_by_tier": {"interactive": 300.0, "batch": 200.0}}
        _write_run(tmp_path, "s1_V2D_C06_r00")
        att = tmp_path / "runs" / "s1_V2D_C06_r00" / "attempt1"
        (att / "trace_summary.json").write_text(json.dumps({"exec_ms_by_tier": {"interactive": 9000.0}}))
        *_rest, trace = an.load_attempt(att)
        assert trace == [{"tier": "interactive", "exec_ms": 9000.0}]
