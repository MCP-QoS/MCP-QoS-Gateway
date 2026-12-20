"""The confirmatory E16 plans against the frozen protocol and Amendments 1-4 (docs/21)."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from experiments.e16.run import CAPACITIES, build_plan

N, N_REF, SEED = 12, 5, 16
ADAPTIVE = {"V0", "V1", "V2D", "B3", "B4"}
REFS = {"B1", "B2"}
ROOT = Path("results/e16")


def _plan(stage):
    return build_plan(stage, N, N_REF, SEED, include_b3=True)


def _count(plan):
    return Counter((r["variant"], r["C0"], r["C1"]) for r in plan)


class TestStage1:
    def test_counts(self):
        p = _plan("s1")
        assert len(p) == 420
        c = _count(p)
        for v in ADAPTIVE:
            for cap in CAPACITIES:
                assert c[(v, cap, None)] == N
        for v in REFS:
            for cap in CAPACITIES:
                assert c[(v, cap, None)] == N_REF

    def test_conditions(self):
        p = _plan("s1")
        assert {r["variant"] for r in p} == ADAPTIVE | REFS
        assert {r["C0"] for r in p} == set(CAPACITIES)
        assert all(r["C1"] is None and r["duration_s"] == 90.0 and r["steady_from_s"] == 60.0 for r in p)
        assert all(r["lane_fraction"] == 0.0 for r in p)


class TestStage2:
    def test_counts_and_lane(self):
        p = _plan("s2")
        assert len(p) == 96
        assert {r["variant"] for r in p} == {"V2D", "V2A", "V2DL", "V2AL"}
        assert {r["C0"] for r in p} == {6, 10}
        c = _count(p)
        assert all(n == N for n in c.values()) and len(c) == 8
        for r in p:
            assert r["lane_fraction"] == (0.25 if r["variant"].endswith("L") else 0.0)


class TestStage3:
    def test_counts_and_shift(self):
        p = _plan("s3")
        assert len(p) == 140
        c = _count(p)
        for v in ADAPTIVE:
            for a, b in ((10, 4), (4, 10)):
                assert c[(v, a, b)] == N
        for v in REFS:
            for a, b in ((10, 4), (4, 10)):
                assert c[(v, a, b)] == N_REF
        assert all(r["duration_s"] == 150.0 and r["shift_at_s"] == 75.0 and r["steady_from_s"] == 120.0 for r in p)


@pytest.mark.parametrize("stage", ["s1", "s2", "s3"])
class TestAllStages:
    def test_ids_unique_and_prefixed(self, stage):
        ids = [r["run_id"] for r in _plan(stage)]
        assert len(ids) == len(set(ids)) and all(i.startswith(f"{stage}_") for i in ids)

    def test_seed_is_shared_across_variants_within_a_cell_and_rep(self, stage):
        by_cell = {}
        for r in _plan(stage):
            by_cell.setdefault((r["C0"], r["C1"], r["rep"]), set()).add(r["seed"])
        assert all(len(s) == 1 for s in by_cell.values())
        seeds = [next(iter(s)) for s in by_cell.values()]
        assert len(seeds) == len(set(seeds))           # distinct cells get distinct seeds

    def test_replicate_blocks_are_contiguous_and_shuffled(self, stage):
        p = _plan(stage)
        reps = [r["rep"] for r in p]
        assert reps == sorted(reps)                    # block r finishes before block r+1 starts
        first = [(r["variant"], r["C0"], r["C1"]) for r in p if r["rep"] == 0]
        assert first != sorted(first)                  # order inside a block is randomised

    def test_reference_replications_do_not_exceed_n_ref(self, stage):
        assert all(r["rep"] < N_REF for r in _plan(stage) if r["variant"] in REFS)
        assert all(r["rep"] < N for r in _plan(stage))

    def test_deterministic(self, stage):
        assert _plan(stage) == _plan(stage)

    def test_no_pilot_runs_and_b3_included(self, stage):
        p = _plan(stage)
        assert not [r for r in p if r["stage"] == "pilot"]
        assert any(r["variant"] == "B3" for r in p) == (stage != "s2")


@pytest.mark.parametrize("stage", ["s1", "s2", "s3"])
def test_committed_plan_matches_regeneration(stage):
    path = ROOT / f"plan_{stage}.json"
    if not path.exists():
        pytest.skip("plan not generated yet")
    doc = json.loads(path.read_text())
    assert (doc["n"], doc["n_ref"], doc["seed"], doc["include_b3"]) == (N, N_REF, SEED, True)
    assert doc["runs"] == _plan(stage)
