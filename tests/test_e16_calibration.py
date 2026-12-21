"""The §4.3 saturation criterion must use the run-wide service floor (docs/21c)."""
from __future__ import annotations

import pytest

from experiments.e16.run import _git, saturation_from_state


def _state(windows):
    return [{"t": 100.0 + i, "backend": {"mean_server_ms": m, "min_server_ms": lo}} for i, (m, lo) in enumerate(windows)]


def test_heavily_saturated_stub_is_saturated_even_though_every_window_min_is_inflated():
    # 80 ms service, 800 ms mean once the internal queue builds. Early windows still see an unqueued call.
    early = [(150.0, 80.0)] * 5
    late = [(800.0, 700.0)] * 40            # window min is queue-inflated: the old metric saw only 100 ms of wait
    res = saturation_from_state(_state(early + late), 100.0, 45.0, n_rows=1700, c=3)
    assert res["service_ms"] == 80.0
    assert res["internal_wait_ms"] == pytest.approx(720.0, abs=1.0)
    assert res["ratio"] == pytest.approx(9.0, abs=0.1) and res["saturated"] is True
    assert res["throughput_per_slot_rps"] == pytest.approx(1700 / 45 / 3, abs=0.01)


def test_unsaturated_stub_is_reported_unsaturated():
    res = saturation_from_state(_state([(85.0, 80.0)] * 45), 100.0, 45.0)
    assert res["saturated"] is False and res["ratio"] < 0.5


def test_no_usable_samples_is_not_saturated():
    assert saturation_from_state([], 0.0, 45.0)["saturated"] is False
    assert saturation_from_state([{"t": 1.0, "backend": None}], 0.0, 45.0)["ratio"] is None


def test_git_dirty_flag_ignores_results_directory(tmp_path, monkeypatch):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    (tmp_path / "results" / "e16").mkdir(parents=True)
    (tmp_path / "results" / "e16" / "f.csv").write_text("x")
    monkeypatch.chdir(tmp_path)
    assert _git()["dirty"] is False
    (tmp_path / "code.py").write_text("x")
    assert _git()["dirty"] is True
