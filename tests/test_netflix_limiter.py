"""The Netflix limiter adapter (E20, docs/24). Tests that start Java are skipped without the JDK and jars."""
from __future__ import annotations

import random

import pytest

from experiments.netflix_limiter import ROOT, Gradient2, sample

needs_java = pytest.mark.skipif(not (ROOT / ".tools/java/core-0.5.4.jar").exists(), reason="JDK and jars not installed")


class Formula:
    """Gradient2 written out from its documentation, to check what reaches the library."""

    def __init__(self, low: int, high: int) -> None:
        self.low, self.high, self.limit, self.long, self.n, self.sum = low, high, 32.0, 0.0, 0, 0.0

    def on_call(self, rtt: float, in_flight: int) -> int:
        if self.n < 10:
            self.n, self.sum = self.n + 1, self.sum + rtt
            self.long = self.sum / self.n
        else:
            self.long += (rtt - self.long) * 2 / 601
        long = self.long
        if long / rtt > 2:
            self.long *= .95
        if in_flight >= self.limit / 2:
            new = self.limit * max(.5, min(1., 1.5 * long / rtt)) + 4
            self.limit = max(self.low, min(self.high, .8 * self.limit + .2 * new))
        return int(self.limit)


def test_sample_excludes_the_gateway_queue():
    row = {"ts_ns": 1_000_000, "serialize_ms": 1.0, "queue_ms": 2.0, "exec_ms": 5.0, "in_flight": 3}
    assert sample(row) == (4_000_000, 5_000_000, 3)


@needs_java
def test_library_follows_the_published_formula():
    rng, lib, ref = random.Random(1), Gradient2("call"), Formula(1, 32)
    seen = set()
    for i in range(1500):
        rtt = int(rng.lognormvariate(0, .6) * (2e6 if i < 500 else 2e7 if i < 1000 else 3e6))
        k = rng.randint(1, 32)
        got = lib.on_call(i, rtt, k)
        assert got == ref.on_call(rtt, k)
        seen.add(got)
    lib.close()
    assert len(seen) > 5      # the limit did move


@needs_java
def test_window_mode_updates_once_per_window():
    lib = Gradient2("window")
    out = [lib.on_call(i * 10_000_000, 5_000_000 * (1 + 20 * (i > 1200)), 32) for i in range(1600)]
    lib.close()
    changes = [i for i, (a, b) in enumerate(zip(out, out[1:])) if a != b]
    assert changes and min(b - a for a, b in zip(changes, changes[1:])) >= 90    # about 100 calls per second
