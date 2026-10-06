"""Unit tests for control.qpc_controller._Probe — state machine transitions."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from control.qpc_controller import (
    _Probe, KNEE_RATIO, SHIFT_RATIO, SHIFT_STREAK,
    _load_probe_state, _save_probe_state, _MAX_STATE_AGE,
)
from control.estimator import BackendEstimate, Estimator


# ── helpers ────────────────────────────────────────────────────────────────────

def _be(cap: int = 8, saturated: bool = False) -> BackendEstimate:
    """BackendEstimate with controlled xput_by_cap."""
    b = BackendEstimate()
    b.saturated = saturated
    if cap > 0:
        b.xput_by_cap[cap] = 100.0
    return b


# ── idle transitions ───────────────────────────────────────────────────────────

class TestIdleTransitions:
    def test_idle_not_saturated(self):
        """idle + not saturated → stays idle, returns budget."""
        p = _Probe(budget_cap=32, dwell=2)
        b = _be(saturated=False)
        cap = p.step(saturated=False, est_backend=b)
        assert p.phase == "idle"
        assert cap == 32

    def test_idle_to_down_on_saturation(self):
        """idle + saturated → transitions to down, age resets."""
        p = _Probe(budget_cap=32, dwell=2)
        b = _be(saturated=True)
        p.step(saturated=True, est_backend=b)
        assert p.phase == "down"

    def test_idle_stays_idle_when_not_saturated(self):
        """idle + not saturated for many steps → stays idle."""
        p = _Probe(budget_cap=32, dwell=2)
        for _ in range(10):
            p.step(saturated=False, est_backend=_be())
        assert p.phase == "idle"
        assert p.cap == 32


# ── down phase ─────────────────────────────────────────────────────────────────

class TestDownPhase:
    def test_down_waits_for_dwell(self):
        """down phase holds at the cap for `dwell` intervals."""
        p = _Probe(budget_cap=32, dwell=3)
        b = _be(cap=32, saturated=True)
        p.step(saturated=True, est_backend=b)
        assert p.phase == "down"
        # Still within dwell, cap should not change
        for _ in range(2):
            p.step(saturated=True, est_backend=b)
        assert p.cap == 32

    def test_down_descends_after_dwell_no_xput(self):
        """down + dwell elapsed + cap not in x → descends via //4."""
        p = _Probe(budget_cap=32, dwell=2)
        b = BackendEstimate()
        b.saturated = True
        # No xput_by_cap entries → will skip after 2*dwell
        p.step(saturated=True, est_backend=b)  # idle→down, age=0
        # Step 2: age=1, dwell(2) not met yet
        p.step(saturated=True, est_backend=b)
        # Step 3: age=2, dwell met. cap(32) not in x. age(2) < 2*dwell(4). Return 32.
        p.step(saturated=True, est_backend=b)
        # Step 4: age=3, 3 < 4. Return 32.
        p.step(saturated=True, est_backend=b)
        # Step 5: age=4, 4 >= 4. cap>1. → cap=8, age=0.
        p.step(saturated=True, est_backend=b)
        assert p.cap == 8

    def test_down_descends_on_lossless(self):
        """down + xput flat across levels → continues descending to floor."""
        p = _Probe(budget_cap=32, dwell=1)
        b = BackendEstimate()
        b.saturated = True
        # Probe descends by //4: 32→8→2→1. Record xput at each visited level.
        for c in [32, 8, 2, 1]:
            b.xput_by_cap[c] = 100.0
        for _ in range(10):
            p.step(saturated=True, est_backend=b)
            if p.phase == "settled":
                break
        assert p.phase == "settled"
        # All lossless, settles at floor (cap=1, cap<=1 → settled)
        assert p.cap == 1

    def test_down_settles_on_decisive_drop(self):
        """down + throughput drop → settles at the lossless level above the drop."""
        p = _Probe(budget_cap=32, dwell=1)
        b = BackendEstimate()
        b.saturated = True
        # Probe visits: 32→8→2→1 (//4 descent). Put a drop at cap=1.
        # At cap=1: above=[32,8], prev=8. x[1]=30 < 0.65*x[8]=65 → settle at cap=8.
        b.xput_by_cap = {32: 100.0, 8: 100.0, 1: 30.0}
        for _ in range(10):
            p.step(saturated=True, est_backend=b)
            if p.phase == "settled":
                break
        assert p.phase == "settled"
        # 32 and 8 are lossless; 1 drops → settle at 8 (smallest lossless)
        assert p.cap == 8

    def test_down_settles_at_floor(self):
        """down + cap=1 + still saturated → settles at floor."""
        p = _Probe(budget_cap=32, dwell=1)
        b = BackendEstimate()
        b.saturated = True
        b.xput_by_cap = {32: 100.0, 1: 100.0}
        for _ in range(20):
            p.step(saturated=True, est_backend=b)
            if p.phase == "settled":
                break
        assert p.phase == "settled"
        assert p.cap == 1


# ── settled phase ──────────────────────────────────────────────────────────────

class TestSettledPhase:
    def test_settled_stays_when_no_shift(self):
        """settled + throughput stable → stays settled, no re-identification."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.age = 0
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 100.0}  # same as anchor
        for _ in range(10):
            p.step(saturated=True, est_backend=b)
        assert p.phase == "settled"
        assert p.cap == 8
        assert p.reidentified is False

    def test_settled_detects_shift(self):
        """settled + large sustained throughput drop → shift detected, re-identifies."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.age = 0
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 35.0}
        detected = False
        for _ in range(SHIFT_STREAK + 2):
            p.step(saturated=True, est_backend=b)
            if p.reidentified:
                detected = True
                break
        assert detected
        # After re-id: warm start at 2x old cap, in down phase
        assert p.phase == "down"
        assert p.cap == 16  # warm = max(2, min(32, 8*2))
        assert p.settled_x is None

    def test_settled_resets_streak_on_recovery(self):
        """settled + brief dip then recovery → streak resets."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 35.0}  # dip
        for _ in range(3):
            p.step(saturated=True, est_backend=b)
        assert p._shift_streak == 3
        # Recovery
        b.xput_by_cap = {8: 98.0}
        p.step(saturated=True, est_backend=b)
        assert p._shift_streak == 0

    def test_shift_warm_start(self):
        """After shift, cap warms up from 2x old cap (not full budget)."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 35.0}
        for _ in range(SHIFT_STREAK + 2):
            p.step(saturated=True, est_backend=b)
            if p.reidentified:
                break
        # Warm start: max(2, min(32, 8*2)) = 16
        assert p.cap == 16
        assert p.phase == "down"

    def test_shift_clears_xput_table(self):
        """After shift, the xput_by_cap table is cleared."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 35.0, 16: 90.0}
        for _ in range(SHIFT_STREAK + 2):
            p.step(saturated=True, est_backend=b)
            if p.reidentified:
                break
        assert len(b.xput_by_cap) == 0  # table was cleared

    def test_settled_no_shift_when_small_deviation(self):
        """settled + small throughput change (within SHIFT_RATIO) → no shift."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.settled_x = 100.0
        b = BackendEstimate()
        b.xput_by_cap = {8: 95.0}  # 5% change, well within 40%
        for _ in range(10):
            p.step(saturated=True, est_backend=b)
        assert p.reidentified is False
        assert p._shift_streak == 0


# ── reset ──────────────────────────────────────────────────────────────────────

class TestReset:
    def test_reset(self):
        """reset() returns to idle at budget cap."""
        p = _Probe(budget_cap=16, dwell=2)
        p.phase = "settled"
        p.cap = 4
        p.settled_x = 50.0
        p._shift_streak = 3
        p.reset()
        assert p.phase == "idle"
        assert p.cap == 16
        assert p.settled_x is None
        assert p._shift_streak == 0


# ── edge cases ─────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_budget_cap_1(self):
        """budget_cap=1: serialized backend, probe cannot descend."""
        p = _Probe(budget_cap=1, dwell=1)
        b = _be(cap=1, saturated=True)
        for _ in range(5):
            p.step(saturated=True, est_backend=b)
        assert p.cap >= 1

    def test_dwell_0(self):
        """dwell=0: every interval is a dwell interval, steps immediately."""
        p = _Probe(budget_cap=32, dwell=0)
        b = BackendEstimate()
        b.saturated = True
        b.xput_by_cap = {}
        # Should descend immediately
        p.step(saturated=True, est_backend=b)
        p.step(saturated=True, est_backend=b)
        assert p.cap < 32

    def test_not_saturated_resets_to_idle(self):
        """Not saturated during down phase → transitions back to idle after dwell."""
        p = _Probe(budget_cap=32, dwell=2)
        b = _be(saturated=True)
        p.step(saturated=True, est_backend=b)  # idle → down
        assert p.phase == "down"
        # Stop saturating
        b2 = _be(saturated=False)
        for _ in range(3):
            p.step(saturated=False, est_backend=b2)
        assert p.phase == "idle"
        assert p.cap == 32

    def test_budget_cap_of_2(self):
        """budget_cap=2: small budget, probe descends to floor."""
        p = _Probe(budget_cap=2, dwell=1)
        b = BackendEstimate()
        b.saturated = True
        b.xput_by_cap = {2: 100.0, 1: 30.0}
        for _ in range(10):
            p.step(saturated=True, est_backend=b)
            if p.phase == "settled":
                break
        assert p.phase == "settled"
        assert p.cap <= 2


# ── persistence (snapshot / restore / load / save) ─────────────────────────────

class TestPersistence:
    def test_snapshot_roundtrip(self):
        """snapshot() captures phase/cap/settled_x; restore() recovers them."""
        p = _Probe(budget_cap=32, dwell=1)
        p.phase = "settled"
        p.cap = 8
        p.settled_x = 95.5
        p._shift_streak = 3  # transient, should NOT be persisted
        snap = p.snapshot()
        assert snap["phase"] == "settled"
        assert snap["cap"] == 8
        assert snap["settled_x"] == 95.5
        # Restore into a fresh probe
        p2 = _Probe(budget_cap=32, dwell=1)
        p2.restore(snap)
        assert p2.phase == "settled"
        assert p2.cap == 8
        assert p2.settled_x == 95.5
        assert p2.age == 0  # age always resets

    def test_restore_defaults_on_empty(self):
        """restore({}) falls back to budget cap / idle."""
        p = _Probe(budget_cap=16, dwell=2)
        p.restore({})
        assert p.phase == "idle"
        assert p.cap == 16
        assert p.settled_x is None

    def test_save_and_load_roundtrip(self):
        """_save_probe_state → _load_probe_state preserves data."""
        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "probe_state.json"
            with patch("control.qpc_controller._STATE_FILE", state_file):
                # Create a probe in settled state
                p = _Probe(budget_cap=32, dwell=1)
                p.phase = "settled"
                p.cap = 8
                p.settled_x = 90.0
                # Create estimator with xput data
                est = Estimator()
                est.backends["postgres"] = BackendEstimate()
                est.backends["postgres"].xput_by_cap = {8: 90.0, 4: 45.0}
                probes = {"postgres": p}
                # Save
                _save_probe_state(probes, est)
                # Load
                loaded = _load_probe_state()
                assert loaded is not None
                assert loaded["probes"]["postgres"]["phase"] == "settled"
                assert loaded["probes"]["postgres"]["cap"] == 8
                assert loaded["xput_by_cap"]["postgres"]["8"] == 90.0

    def test_load_returns_none_when_stale(self):
        """_load_probe_state returns None if state file is older than _MAX_STATE_AGE."""
        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "probe_state.json"
            with patch("control.qpc_controller._STATE_FILE", state_file):
                # Write a state file with old timestamp
                data = {
                    "ts": time.time() - _MAX_STATE_AGE - 100,
                    "probes": {"postgres": {"phase": "settled", "cap": 8, "settled_x": 90.0}},
                    "xput_by_cap": {"postgres": {"8": 90.0}},
                }
                state_file.write_text(json.dumps(data))
                assert _load_probe_state() is None

    def test_load_returns_none_when_missing(self):
        """_load_probe_state returns None when file does not exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "nonexistent.json"
            with patch("control.qpc_controller._STATE_FILE", state_file):
                assert _load_probe_state() is None

    def test_load_returns_none_when_corrupt(self):
        """_load_probe_state returns None on invalid JSON."""
        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "probe_state.json"
            with patch("control.qpc_controller._STATE_FILE", state_file):
                state_file.write_text("{invalid json")
                assert _load_probe_state() is None


class TestWarmStartOptOut:
    """Experiments run with warm_start=False: a run must neither inherit nor leave behind
    probe state, otherwise consecutive reps are coupled and the probe gains foreknowledge."""

    def _run(self, state_file: Path, warm_start: bool) -> None:
        from control import qpc_controller
        with patch.object(qpc_controller, "_STATE_FILE", state_file), \
                patch.object(qpc_controller, "_STATE_DIR", state_file.parent):
            # Unreachable proxy: every interval is a telemetry miss; the loop just ticks.
            qpc_controller.run("http://127.0.0.1:9", interval=0.05, epsilon=0.05, dwell=1,
                               budget_cap=32, duration=0.2,
                               log_path=str(state_file.parent / "log.jsonl"), window_s=2.0,
                               warm_start=warm_start)

    def test_no_warm_start_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            sf = Path(d) / "probe_state.json"
            self._run(sf, warm_start=False)
            assert not sf.exists()

    def test_no_warm_start_ignores_existing_state(self):
        with tempfile.TemporaryDirectory() as d:
            sf = Path(d) / "probe_state.json"
            stale = json.dumps({"ts": time.time(), "probes": {"postgres": {"phase": "settled",
                                "cap": 2, "settled_x": 9.0}}, "xput_by_cap": {"postgres": {}}})
            sf.write_text(stale)
            self._run(sf, warm_start=False)
            assert sf.read_text() == stale   # neither consumed nor overwritten

    def test_default_still_saves_on_exit(self):
        with tempfile.TemporaryDirectory() as d:
            sf = Path(d) / "probe_state.json"
            self._run(sf, warm_start=True)
            assert sf.exists()
